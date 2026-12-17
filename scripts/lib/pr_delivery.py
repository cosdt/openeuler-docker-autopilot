"""PR evidence composition and push/create cleanup orchestration."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from scripts.lib.candidate_bundle import (
    CandidateBundle,
    junit_pass_rate,
    promote_candidate,
)
from scripts.lib.git_workspace import TargetWorkspace
from scripts.lib.gitcode_client import (
    DeliveryConfig,
    GitCodeClient,
    GitCodeResource,
)
from scripts.lib.oe_upgrade_activity import task_marker
from scripts.lib.pr_template import (
    SCENARIO_LABELS,
    render_footer,
    render_pr_body,
    render_section,
)
from scripts.lib.target_contract import native_checks_pass


TARGET_SOURCE = "https://gitcode.com/openeuler/openeuler-docker-images.git"
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_REF_CHARS_RE = re.compile(r"^[A-Za-z0-9._+/-]+$")

GitRunner = Callable[
    [Path, Sequence[str], Mapping[str, str]],
    subprocess.CompletedProcess,
]


class PRDeliveryError(RuntimeError):
    """Raised when delivery policy refuses or cleanup cannot restore safety."""


class GitDeliveryError(RuntimeError):
    """Raised when a branch delivery cannot be performed safely."""


class ForkPRPipelineError(RuntimeError):
    """Raised when fork delivery is not configured safely."""


def calculate_confidence(
    build_success: Mapping[str, bool],
    test_pass_rate: Mapping[str, float],
    hadolint_violations: int,
    meta_consistent: bool,
) -> dict[str, object]:
    """Score only evidence already required by validated PR delivery."""
    build_score = 0.35
    if not build_success.get("amd64", False):
        build_score *= 0.5
    if not build_success.get("arm64", False):
        build_score *= 0.5
    test_average = (
        test_pass_rate.get("amd64", 0) + test_pass_rate.get("arm64", 0)
    ) / 2
    test_score = 0.30 * test_average
    lint_score = 0.20 * max(0, 1 - hadolint_violations * 0.1)
    meta_score = 0.15 if meta_consistent else 0
    total = build_score + test_score + lint_score + meta_score
    level = "auto-merge" if total >= 0.85 else "review" if total >= 0.75 else "loop"
    return {
        "score": round(total, 3),
        "level": level,
        "details": {
            "build": round(build_score, 3),
            "test": round(test_score, 3),
            "lint": round(lint_score, 3),
            "meta": round(meta_score, 3),
        },
    }


@dataclass(frozen=True)
class PullRequestContent:
    title: str
    body: str


def _validate_branch(branch: str) -> str:
    if not branch.startswith("auto/"):
        raise GitDeliveryError("working branch must be under auto/")
    if not _REF_CHARS_RE.fullmatch(branch):
        raise GitDeliveryError("working branch contains unsafe ref characters")
    segments = branch.split("/")
    if any(
        not segment
        or segment in {".", ".."}
        or segment.startswith(".")
        or segment.endswith((".", ".lock"))
        for segment in segments
    ):
        raise GitDeliveryError("working branch is not a safe Git ref")
    if ".." in branch or "@{" in branch:
        raise GitDeliveryError("working branch is not a safe Git ref")
    return f"refs/heads/{branch}"


def _remote_url(config: DeliveryConfig) -> str:
    return f"https://gitcode.com/{config.push_repo}.git"


def _default_git_runner(
    repo: Path,
    args: Sequence[str],
    env: Mapping[str, str],
) -> subprocess.CompletedProcess:
    process_env = os.environ.copy()
    process_env.update(env)
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
        env=process_env,
    )


@contextmanager
def _credential_environment(
    token: str,
    username: str,
) -> Iterator[dict[str, str]]:
    with tempfile.TemporaryDirectory(prefix="oe-gitcode-askpass-") as directory:
        askpass = Path(directory) / "askpass.sh"
        askpass.write_text(
            "\n".join(
                (
                    "#!/bin/sh",
                    'case "$1" in',
                    '  *sername*) printf "%s\\n" "$OE_GITCODE_USERNAME" ;;',
                    '  *assword*) printf "%s\\n" "$OE_GITCODE_TOKEN" ;;',
                    "  *) exit 1 ;;",
                    "esac",
                    "",
                )
            ),
            encoding="utf-8",
        )
        askpass.chmod(0o700)
        yield {
            "GIT_ASKPASS": str(askpass),
            "GIT_TERMINAL_PROMPT": "0",
            "OE_GITCODE_USERNAME": username,
            "OE_GITCODE_TOKEN": token,
        }


def _run_git(
    runner: GitRunner,
    repo: Path,
    args: Sequence[str],
    env: Mapping[str, str],
    token: str,
) -> subprocess.CompletedProcess:
    result = runner(repo, args, env)
    if result.returncode != 0:
        detail = str(result.stderr or result.stdout or "Git command failed")
        detail = detail.replace(token, "REDACTED").strip()
        raise GitDeliveryError(detail)
    return result


def _observed_remote_sha(
    *,
    runner: GitRunner,
    repo: Path,
    remote: str,
    ref: str,
    env: Mapping[str, str],
    token: str,
) -> str:
    result = _run_git(
        runner,
        repo,
        ["ls-remote", remote, ref],
        env,
        token,
    )
    output = str(result.stdout or "").strip()
    if not output:
        return ""
    lines = output.splitlines()
    if len(lines) != 1:
        raise GitDeliveryError("ls-remote returned multiple branch matches")
    fields = lines[0].split()
    if len(fields) != 2 or fields[1] != ref or not _SHA_RE.fullmatch(fields[0]):
        raise GitDeliveryError("ls-remote returned an invalid branch record")
    return fields[0]


def _delivery_preflight(
    *,
    repo: Path,
    config: DeliveryConfig,
    branch: str,
    username: str,
    token: str,
) -> tuple[Path, str]:
    if not config.allows_branch_push:
        raise GitDeliveryError(
            f"delivery mode {config.delivery_mode} forbids branch writes"
        )
    if not token:
        raise GitDeliveryError("GitCode token is required")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", username):
        raise GitDeliveryError("GitCode username is required and must be safe")
    repo = Path(repo)
    if not repo.is_dir():
        raise GitDeliveryError("Git workspace does not exist")
    return repo, _validate_branch(branch)


def push_working_branch(
    *,
    repo: Path,
    config: DeliveryConfig,
    branch: str,
    username: str,
    token: str,
    runner: GitRunner = _default_git_runner,
) -> None:
    repo, ref = _delivery_preflight(
        repo=repo,
        config=config,
        branch=branch,
        username=username,
        token=token,
    )
    remote = _remote_url(config)
    with _credential_environment(token, username) as env:
        observed_sha = _observed_remote_sha(
            runner=runner,
            repo=repo,
            remote=remote,
            ref=ref,
            env=env,
            token=token,
        )
        if config.environment == "production" and observed_sha:
            raise GitDeliveryError(
                "production delivery branch already exists; refusing to overwrite it"
            )
        _run_git(
            runner,
            repo,
            [
                "push",
                f"--force-with-lease={ref}:{observed_sha}",
                remote,
                f"HEAD:{ref}",
            ],
            env,
            token,
        )


def delete_working_branch(
    *,
    repo: Path,
    config: DeliveryConfig,
    branch: str,
    username: str,
    token: str,
    runner: GitRunner = _default_git_runner,
) -> bool:
    repo, ref = _delivery_preflight(
        repo=repo,
        config=config,
        branch=branch,
        username=username,
        token=token,
    )
    remote = _remote_url(config)
    with _credential_environment(token, username) as env:
        observed_sha = _observed_remote_sha(
            runner=runner,
            repo=repo,
            remote=remote,
            ref=ref,
            env=env,
            token=token,
        )
        if not observed_sha:
            return False
        _run_git(
            runner,
            repo,
            [
                "push",
                f"--force-with-lease={ref}:{observed_sha}",
                remote,
                f":{ref}",
            ],
            env,
            token,
        )
        return True


def _load_json(path: Path, label: str) -> Mapping[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PRDeliveryError(f"{label} evidence is invalid") from error
    if not isinstance(payload, dict):
        raise PRDeliveryError(f"{label} evidence must be an object")
    return payload


def _brief(value: object, *, limit: int = 300) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return "No summary recorded."
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _hadolint_violation_count(root: Path) -> int:
    path = root / "reports" / "hadolint.txt"
    if not path.is_file():
        raise PRDeliveryError("Hadolint evidence is required")
    return sum(
        1
        for line in path.read_text(errors="replace", encoding="utf-8").splitlines()
        if re.search(r"\b(?:DL|SC)[0-9]{4}\b", line)
    )


def _qa_review_lines(root: Path, prefix: str, label: str) -> tuple[str, ...]:
    def round_number(path: Path) -> int:
        match = re.search(r"-round([0-9]+)\.json$", path.name)
        return int(match.group(1)) if match else 0

    paths = sorted(
        (root / "reports" / "agents").glob(f"{prefix}-round*.json"),
        key=round_number,
    )
    lines = [f"### {label}审查", ""]
    if not paths:
        raise PRDeliveryError(f"{prefix} QA evidence is required")

    reports = []
    for path in paths:
        report = _load_json(path, f"{prefix} round {round_number(path)}")
        status = str(report.get("status", "unknown"))
        if status not in {"approved", "needs_fix"}:
            raise PRDeliveryError(f"{prefix} evidence has an invalid status")
        reports.append((round_number(path), status, report))

    sequence = [(number, status) for number, status, _ in reports]
    valid_sequence = sequence == [(1, "approved")] or (
        len(sequence) == 2
        and sequence[0] == (1, "needs_fix")
        and sequence[1][0] == 2
    )
    if not valid_sequence:
        raise PRDeliveryError(f"{prefix} QA round sequence is invalid")

    final_status = reports[-1][1]
    rounds = len(reports)
    qa_status_cn = {"approved": "通过", "needs_fix": "需修复"}
    lines.append(
        f"- 最终结果：{qa_status_cn.get(final_status, final_status)}"
        f"（共 {rounds} 轮）。"
    )
    coverage = reports[-1][2].get("coverage_score")
    if coverage is not None:
        lines.append(f"- 覆盖率评分：`{coverage}`。")
    for number, status, report in reports:
        lines.append(
            f"- 第 {number} 轮：{qa_status_cn.get(status, status)} — "
            f"{_brief(report.get('summary'))}"
        )
        harness = report.get("harness")
        if not isinstance(harness, dict):
            harness = {}
        snapshot = harness.get("snapshot")
        if isinstance(snapshot, dict):
            snapshot_status = _brief(snapshot.get("status"), limit=30)
            if snapshot_status == "full":
                binaries = snapshot.get("hashed_binary_files")
                if isinstance(binaries, list) and binaries:
                    lines.append(
                        "  - 审查输入：完整（`full`）；"
                        f"`{len(binaries)}` 个二进制文件仅做哈希。"
                    )
                else:
                    lines.append("  - 审查输入：`full`。")
            elif snapshot_status:
                lines.append(
                    f"  - 审查输入：`{snapshot_status}`（部分）。"
                )
                compacted = snapshot.get("compacted_files")
                if isinstance(compacted, list) and compacted:
                    visible = ", ".join(
                        f"`{_brief(path, limit=120)}`"
                        for path in compacted[:3]
                    )
                    lines.append(f"  - 已压缩文件：{visible}。")
        warnings = harness.get("protocol_warnings")
        if isinstance(warnings, list):
            for warning in warnings:
                if not isinstance(warning, dict):
                    continue
                message = _brief(warning.get("message"), limit=300)
                if message:
                    lines.append(f"  - 协议告警 — {message}")
        issues = report.get("issues")
        if not isinstance(issues, list):
            continue
        for issue in issues[:3]:
            if not isinstance(issue, dict):
                continue
            severity = _brief(issue.get("severity", "unknown"), limit=30)
            description = _brief(issue.get("description"), limit=300)
            file = (
                _brief(issue.get("file"), limit=200)
                if issue.get("file")
                else ""
            )
            location = f"`{file}`: " if file else ""
            lines.append(f"  - `{severity}` — {location}{description}")
        if len(issues) > 3:
            lines.append(
                f"  - 其余 {len(issues) - 3} 条问题保留在验证产物中。"
            )
    lines.append("")
    return tuple(lines)


def _fixer_process_lines(
    root: Path,
    *,
    architectures: Sequence[str] = ("x86_64", "aarch64"),
) -> tuple[str, ...]:
    pattern = re.compile(
        r"^fixer-native-(?P<architecture>[A-Za-z0-9_]+)"
        r"-round(?P<round>[0-9]+)"
        r"(?:-attempt(?P<attempt>[0-9]+))?\.json$"
    )

    def report_order(path: Path) -> tuple[int, int, str]:
        match = pattern.fullmatch(path.name)
        if match is None:
            raise PRDeliveryError("native Fixer evidence filename is invalid")
        return (
            int(match.group("round")),
            int(match.group("attempt") or 1),
            match.group("architecture"),
        )

    paths = sorted(
        (root / "reports" / "agents").rglob("fixer-native-*.json"),
        key=report_order,
    )
    lines = [
        "## 修复过程",
        "",
        f"- 原生 Fixer 调用次数：`{len(paths)}`。",
    ]
    arch_text = "、".join(
        f"`{architecture}`" for architecture in architectures
    )
    if not paths:
        return (
            *lines,
            "- 无需原生修复。",
            f"- 最终结果：候选已通过 {arch_text} 封存原生验证。",
            "",
        )

    for path in paths:
        match = pattern.fullmatch(path.name)
        if match is None:
            raise PRDeliveryError("native Fixer evidence filename is invalid")
        report = _load_json(path, "native Fixer")
        if report.get("success") is not True:
            raise PRDeliveryError("native Fixer evidence did not succeed")
        review = report.get("_input_review")
        if not isinstance(review, dict):
            raise PRDeliveryError("native Fixer input review is invalid")
        kind = _brief(review.get("kind", "unknown"), limit=80)
        status = _brief(report.get("status", "fixed"), limit=30)
        round_number = int(match.group("round"))
        attempt = int(match.group("attempt") or 1)
        lines.append(
            f"- 第 {round_number} 轮，第 {attempt} 次尝试：`{status}` — "
            f"{_brief(report.get('summary'))}"
        )

        reviewed_architectures = review.get("architectures")
        failed_architectures: list[str] = []
        if isinstance(reviewed_architectures, dict):
            failed_architectures = [
                str(name)
                for name, evidence in reviewed_architectures.items()
                if not isinstance(evidence, dict)
                or evidence.get("status") != "passed"
            ]
            architecture_order = {"x86_64": 0, "aarch64": 1}
            failed_architectures.sort(
                key=lambda name: (architecture_order.get(name, 2), name)
            )
        elif review.get("architecture"):
            failed_architectures = [str(review["architecture"])]
        if failed_architectures:
            failed = ", ".join(
                f"`{_brief(name, limit=30)}`"
                for name in failed_architectures
            )
            lines.append(f"  - 触发原因：`{kind}`；失败架构：{failed}。")
        else:
            lines.append(f"  - 触发原因：`{kind}`。")

        changes = report.get("changes")
        if not isinstance(changes, list):
            raise PRDeliveryError("native Fixer changes are invalid")
        for change in changes[:3]:
            if isinstance(change, dict):
                description = _brief(change.get("change"))
                file = change.get("file")
                location = (
                    f"`{_brief(file, limit=200)}` — " if file else ""
                )
                lines.append(f"  - 变更：{location}{description}")
            else:
                lines.append(f"  - 变更：{_brief(change)}")
        if len(changes) > 3:
            lines.append(
                f"  - 其余 {len(changes) - 3} 项变更保留在验证产物中。"
            )

    lines.extend(
        (
            f"- 最终结果：修复后的候选已通过 {arch_text} 封存原生验证。",
            "",
        )
    )
    return tuple(lines)


def _patch_changes(bundle: CandidateBundle) -> tuple[tuple[str, str], ...]:
    try:
        lines = (bundle.root / "changes.patch").read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise PRDeliveryError("candidate patch is unavailable") from error

    changes: list[tuple[str, str]] = []
    path = ""
    status = "Modified"

    def record() -> None:
        if path:
            changes.append((status, path))

    for line in lines:
        match = re.fullmatch(r"diff --git a/(.+) b/(.+)", line)
        if match:
            record()
            path = match.group(2)
            status = "Modified"
        elif line.startswith("new file mode "):
            status = "Added"
        elif line.startswith("deleted file mode "):
            status = "Deleted"
        elif line.startswith("rename to "):
            status = "Renamed"
            path = line.removeprefix("rename to ")
    record()
    if not changes:
        raise PRDeliveryError("candidate patch contains no file changes")
    return tuple(changes)


def compose_pull_request(
    bundle: CandidateBundle,
    *,
    issue_number: int | None = None,
    run_url: str = "",
) -> PullRequestContent:
    task = bundle.task
    architectures = (
        task.architectures
        if task.schema_version == 2
        else ("x86_64", "aarch64")
    )
    changes = _patch_changes(bundle)
    rows: list[tuple[str, str, str, str, str]] = []
    build_success: dict[str, bool] = {}
    test_pass_rates: dict[str, float] = {}
    for architecture in architectures:
        report = _load_json(
            bundle.root / "reports" / f"{architecture}.json",
            architecture,
        )
        if report.get("status") != "passed":
            raise PRDeliveryError(f"{architecture} evidence did not pass")
        checks = report.get("checks")
        if not native_checks_pass(
            checks, oe_upgrade=task.scenario == "oe-upgrade"
        ):
            raise PRDeliveryError(f"{architecture} checks are incomplete")
        confidence_architecture = (
            "amd64" if architecture == "x86_64" else "arm64"
        )
        build_success[confidence_architecture] = True
        test_pass_rates[confidence_architecture] = junit_pass_rate(
            bundle.root / "reports" / f"{architecture}.junit.xml",
            architecture,
        )
        rows.append(
            (
                architecture,
                str(report.get("platform", "")),
                str(report.get("image_id", "")),
                f"{report.get('duration_seconds', '')}s",
                ", ".join(sorted(checks)),
            )
        )
    gates = _load_json(bundle.root / "reports" / "gates.json", "target gates")
    if gates.get("status") != "passed":
        raise PRDeliveryError("deterministic target gates did not pass")
    if gates.get("delivery_allowed") is not True:
        raise PRDeliveryError("deterministic delivery contract did not pass")
    # QA 与原生 Fixer 证据仍做完整性校验，但 PR 正文只给摘要，不再展开内部过程。
    _qa_review_lines(bundle.root, "testcase-qa", "测试用例")
    _fixer_process_lines(bundle.root, architectures=architectures)
    hadolint_violations = _hadolint_violation_count(bundle.root)
    effective_build = {
        "amd64": build_success.get("amd64", True),
        "arm64": build_success.get("arm64", True),
    }
    effective_tests = {
        "amd64": test_pass_rates.get("amd64", 1.0),
        "arm64": test_pass_rates.get("arm64", 1.0),
    }
    confidence = calculate_confidence(
        effective_build,
        effective_tests,
        hadolint_violations,
        True,
    )
    app_path = task.mdu_path or f"{task.domain}/{task.app}"
    markers: tuple[str, ...] = ()
    if task.scenario == "oe-upgrade":
        source_oe = task.derive_from.split("/", 1)[1]
        title = (
            f"[oe-upgrade] {task.mdu_path} {task.version} "
            f"for openEuler {task.os_version}"
        )
        intro = (
            f"本 PR 将 `{app_path}` 应用从 openEuler `{source_oe}` 升级到 "
            f"`{task.os_version}`（应用版本 `{task.version}`）。"
        )
        scenario_label = SCENARIO_LABELS["oe-upgrade"]
        oe_cell = f"`{source_oe}` → `{task.os_version}`"
        origin_row = ("派生自", f"`{task.derive_from}`")
        markers = (task_marker(task.task_key or ""),)
        scenario_note = (
            "本 PR 由场景三（openEuler 版本升级）生成；"
            "已声明架构的原生构建 + 功能测试已在自托管 Runner 上通过。"
        )
        prompt_context = (
            f"场景三 openEuler 版本升级 TaskSpec（app={task.app}, "
            f"mdu_path={task.mdu_path}, version={task.version}, "
            f"derive_from={task.derive_from}, os_version={task.os_version}）、"
            "仓库元数据与测试契约；由升级 Agent/Fixer 生成候选并验证。"
        )
    else:
        title = (
            f"[New Image] Add {task.app} {task.version} "
            f"for openEuler {task.os_version}"
        )
        intro = (
            f"本 PR 新增 `{task.app}` `{task.version}` 镜像，基于 "
            f"[上游源码固定地址]({task.source_url}) 构建，目标 openEuler 版本为 "
            f"`{task.os_version}`。"
        )
        scenario_label = SCENARIO_LABELS["new-image"]
        oe_cell = f"`{task.os_version}`"
        origin_row = (
            "上游源码",
            f"[上游源码固定地址]({task.source_url})",
        )
        scenario_note = (
            "本 PR 由场景一（新增镜像）生成；"
            "双架构原生构建 + 功能测试已在自托管 Runner 上通过。"
        )
        prompt_context = (
            f"场景一新增镜像 TaskSpec（app={task.app}, version={task.version}, "
            f"os_version={task.os_version}, domain={task.domain}, "
            f"source_url={task.source_url}）、仓库目录与元数据规范、上游源码；"
            "由 Image Creator/Testcase Creator/Testcase QA/Fixer 生成与验证。"
        )
    change_status_cn = {
        "Added": "新增",
        "Modified": "修改",
        "Deleted": "删除",
        "Renamed": "重命名",
    }
    overview_rows = [
        ("场景", scenario_label),
        ("应用", f"`{app_path}`"),
        ("版本", f"`{task.version}`"),
        ("openEuler", oe_cell),
        ("目标目录", f"`{app_path}/{task.version}/{task.os_version}/`"),
        origin_row,
        (
            "声明架构",
            "、".join(f"`{value}`" for value in architectures),
        ),
        ("已验证运行", f"`{bundle.manifest.validated_run_id}`"),
        ("候选包 SHA256", f"`{bundle.manifest.content_sha256}`"),
    ]
    change_rows = [
        (change_status_cn.get(status, status), f"`{path}`")
        for status, path in changes
    ]
    gate_text = (
        "通过" if gates.get("status") == "passed" else str(gates.get("status"))
    )
    arch_text = "、".join(f"`{value}`" for value in architectures)
    conclusion_lines = [
        f"- 已验证运行 `{bundle.manifest.validated_run_id}` 晋级，"
        f"{arch_text} 原生构建与功能测试全部通过。",
        f"- 确定性目标契约：{gate_text}；Hadolint 提示：`{hadolint_violations}` 条；"
        f"置信度：`{confidence['score']}`（`{confidence['level']}`）。",
        "- 目标证据：`version_info.json`、"
        + "、".join(f"`{value}.junit.xml`" for value in architectures)
        + "；生产候选证据：`reports/results.json`。",
    ]
    sections = [
        intro,
        "",
        *(
            [*markers, ""]
            if markers
            else []
        ),
        render_section("概览", ("项目", "内容"), overview_rows),
        "",
        render_section("变更", ("状态", "文件"), change_rows),
        "",
        render_section(
            "验证",
            ("架构", "平台", "镜像 ID", "耗时", "通过的检查"),
            rows,
        ),
        "",
        "## 结论",
        "",
        *conclusion_lines,
        "",
        render_footer((scenario_note,), run_url),
    ]
    body = "\n".join(sections)
    return PullRequestContent(
        title=title,
        body=render_pr_body(
            body,
            prompt_context=prompt_context,
            issue_number=issue_number,
        ),
    )


def deliver_promoted_candidate(
    *,
    repo: Path,
    config: DeliveryConfig,
    promotion: Any,
    username: str,
    token: str,
    title: str,
    body: str,
    client: Any,
    issue_number: int | None = None,
    close_related_issue: bool = True,
    push: Callable[..., None] = push_working_branch,
    delete: Callable[..., bool] = delete_working_branch,
) -> Any:
    if not config.allows_branch_push or not config.allows_pr_create:
        raise PRDeliveryError(
            f"delivery mode {config.delivery_mode} forbids PR delivery writes"
        )
    def find_existing() -> GitCodeResource | None:
        matches = [
            pull
            for pull in client.list_pull_requests(
                target_repo=config.target_repo,
                state="open",
                base=config.target_branch,
            )
            if pull.get("head") == config.pr_head(promotion.branch)
        ]
        if len(matches) > 1:
            raise PRDeliveryError(
                "multiple open pull requests use the stable delivery branch"
            )
        if matches:
            number = matches[0].get("number")
            url = str(matches[0].get("url", ""))
            if number is None or not url.startswith("https://"):
                raise PRDeliveryError("existing pull request response is invalid")
            return GitCodeResource(number=int(number), url=url)
        return None

    def link_issue(resource: GitCodeResource) -> None:
        if issue_number is None:
            return
        if resource.number is None:
            raise PRDeliveryError("pull request has no number for Issue linking")
        client.link_pull_request_issue(
            target_repo=config.target_repo,
            pull_number=resource.number,
            issue_number=issue_number,
        )

    if config.duplicate_pr_guard_enabled:
        existing = find_existing()
        if existing is not None:
            link_issue(existing)
            return existing
    push(
        repo=repo,
        config=config,
        branch=promotion.branch,
        username=username,
        token=token,
    )
    try:
        create_args = {
            "config": config,
            "title": title,
            "body": body,
            "branch": promotion.branch,
        }
        if issue_number is not None:
            create_args["issue_number"] = issue_number
            create_args["close_related_issue"] = close_related_issue
        return client.create_pull_request(
            **create_args,
        )
    except Exception:
        # A POST can succeed server-side while its response is lost.  Resolve the
        # stable head branch again before deleting it, otherwise cleanup could
        # destroy the branch backing a PR that was actually created.
        if config.duplicate_pr_guard_enabled:
            existing = find_existing()
            if existing is not None:
                link_issue(existing)
                return existing
        try:
            delete(
                repo=repo,
                config=config,
                branch=promotion.branch,
                username=username,
                token=token,
            )
        except Exception as cleanup_error:
            raise PRDeliveryError(
                "PR creation failed and exact working branch cleanup also failed"
            ) from cleanup_error
        raise


def _github_run_url(run_id: str) -> str:
    """由环境里的仓库信息拼出 GitHub Actions 运行链接；缺信息时返回空串。"""
    repository = os.environ.get("GITHUB_REPOSITORY", "").strip()
    value = str(run_id or "").strip()
    if not repository or not value.isdigit():
        return ""
    server = (
        os.environ.get("GITHUB_SERVER_URL", "https://github.com").strip()
        or "https://github.com"
    )
    return f"{server}/{repository}/actions/runs/{value}"


def deliver_validated_candidate(
    *,
    candidate_dir: Path,
    expected_run_id: str,
    workspace_dir: Path,
    target_source: str,
    config: DeliveryConfig,
    username: str,
    token: str,
    delivery_run_id: str,
    delivery_run_attempt: str,
    source_issue_number: int | None = None,
    close_related_issue: bool = True,
    clone: Callable[..., TargetWorkspace] = TargetWorkspace.clone_at_sha,
    promote: Callable[..., Any] = promote_candidate,
    client_factory: Callable[..., Any] = GitCodeClient,
    deliver: Callable[..., Any] = deliver_promoted_candidate,
) -> Any:
    supported_delivery = (
        config.environment == "test" and config.delivery_mode == "fork_pr"
    ) or (
        config.environment == "production"
        and config.delivery_mode in {"direct_branch_pr", "fork_pr"}
    )
    if not supported_delivery:
        raise ForkPRPipelineError(
            "validated candidate delivery requires fork_pr or production "
            "direct_branch_pr mode"
        )
    if not token:
        raise ForkPRPipelineError("GitCode token is required")
    if not username:
        raise ForkPRPipelineError("GitCode username is required")
    if (
        not delivery_run_id.isdigit()
        or int(delivery_run_id) < 1
        or not delivery_run_attempt.isdigit()
        or int(delivery_run_attempt) < 1
    ):
        raise ForkPRPipelineError(
            "delivery run ID and attempt must be positive integers"
        )
    if source_issue_number is not None and source_issue_number <= 0:
        raise ForkPRPipelineError("source Issue number must be positive")

    bundle = CandidateBundle.verify(
        candidate_dir,
        expected_run_id=expected_run_id,
    )
    delivery_branch = bundle.task.branch
    if config.environment == "test":
        delivery_branch = (
            f"{delivery_branch}-e2e-{delivery_run_id}-a{delivery_run_attempt}"
        )
    workspace = clone(
        target_source,
        workspace_dir,
        branch=config.target_branch,
        expected_sha=bundle.manifest.base_sha,
    )
    if workspace.base_sha != bundle.manifest.base_sha:
        raise ForkPRPipelineError(
            "delivery workspace does not match the validated base SHA"
        )
    promotion = promote(
        candidate_dir=candidate_dir,
        expected_run_id=expected_run_id,
        workspace=workspace,
        branch=delivery_branch,
    )
    content = compose_pull_request(
        bundle,
        issue_number=source_issue_number,
        run_url=_github_run_url(bundle.manifest.validated_run_id),
    )
    client = client_factory(token=token)
    return deliver(
        repo=workspace.path,
        config=config,
        promotion=promotion,
        username=username,
        token=token,
        title=content.title,
        body=content.body,
        client=client,
        issue_number=source_issue_number,
        close_related_issue=close_related_issue,
    )
