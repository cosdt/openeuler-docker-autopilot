#!/usr/bin/env python3
"""Replay one phase-one Dockerfile in a native container.

The command is used twice:

* ``--mode generate --architecture x86_64`` inside ``prepare`` after the
  generation pipeline wrote the candidate.  The agent executes every
  Dockerfile instruction in a live container and fixes failures in place.
* ``--mode replay --architecture aarch64`` in ``replay-aarch64``.  The same
  file is replayed on arm64 and only architecture-specific differences are
  fixed.

Only the Dockerfile, ``tests/test.sh`` and audited supporting files are
accepted from the agent.  The command writes the cumulative patch against the
declared base SHA and, when ``--push`` is given, commits and pushes the
branch.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.harness.upgrade_apply import (  # noqa: E402
    container_verification_section,
)
from scripts.lib import supporting_files, version_upgrade  # noqa: E402
from scripts.lib.agent_policy import build_policy  # noqa: E402
from scripts.lib.agent_runtime import SCRATCH_DIR  # noqa: E402
from scripts.lib.container_replay import (  # noqa: E402
    CandidateReview,
    ContainerReplayError,
    ReplayRejectedError,
    commit_and_push_branch,
    run_container_rounds,
    validate_test_script,
)
from scripts.lib.kunpeng_test_contract import KUNPENG_TEST_CONTRACT_RULES  # noqa: E402
from scripts.lib.pr_template import with_ai_coauthor  # noqa: E402
from scripts.lib.stage_common import (  # noqa: E402
    agent_prompt_file,
    log_stage,
    normalize_repo,
)
from scripts.lib.task_spec import TaskSpec  # noqa: E402

REPLAY_AGENT_ROLE = "image_creator"
REPLAY_REQUIRED_KEYS = ("success", "dockerfile", "summary")
MAX_REPLAY_ROUNDS = 2
DEFAULT_TARGET_REPO = "openeuler/openeuler-docker-images"
REPLAY_TIMEOUT_SECONDS = 7200

_MODE_LEADS = {
    "generate": (
        "生成候选 Dockerfile 只是第一步：必须在真实容器里把它逐条执行、"
        "失败当场修，再返回最终版本。"
    ),
    "replay": (
        "这份候选 Dockerfile 已在 x86_64 的容器里逐条重放通过；本次是在 "
        "aarch64 上对同一份文件再做一次完整重放。只修复与架构相关的问题"
        "（包名、产物名、下载地址的架构差异、编译守卫、依赖可用性），"
        "不要改版本、下载源或 x86_64 下已验证通过的步骤。"
    ),
}


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )
    if check and completed.returncode != 0:
        # capture_output 会吞掉 git 自己的报错；调用方只能看到 "returned non-zero
        # exit status"，线上完全无法定位。把 stderr 带进异常消息里。
        detail = (
            completed.stderr or completed.stdout or ""
        ).strip().replace("\n", " | ")
        raise subprocess.CalledProcessError(
            completed.returncode,
            completed.args,
            output=completed.stdout,
            stderr=f"git {' '.join(args[:2])} failed: {detail[:1500]}",
        )
    return completed


def _stage_worktree(repo: Path) -> None:
    """把工作树改动加入索引，但不碰 Agent 的 scratch 目录。

    ``git add --all -- . ':(exclude).oe-scratch'`` 依赖 pathspec 魔法，一旦
    scratch 已被跟踪又删掉，或其中出现嵌套仓库，命令会直接失败并让整个
    prepare 挂掉。改成「把 scratch 写进本仓库的 .git/info/exclude，再全量
    add」：exclude 只作用于本机工作树、不会被提交，也不会像 pathspec 那样在
    目录不存在时报错。历史遗留在索引里的 scratch 条目再单独摘掉。
    """
    exclude = Path(repo) / ".git" / "info" / "exclude"
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        text = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
        if f"{SCRATCH_DIR}/" not in text:
            with exclude.open("a", encoding="utf-8") as handle:
                handle.write(f"\n{SCRATCH_DIR}/\n")
    except OSError:
        # 只读 .git 也不该阻断交付：退化成下面的 rm --cached 兜底。
        pass
    _git(repo, "add", "--all", "--", ".")
    _git(repo, "rm", "--cached", "-r", "--ignore-unmatch", "--", SCRATCH_DIR)


def _app_root(task: TaskSpec) -> str:
    return task.mdu_path or f"{task.domain}/{task.app}"


def _dockerfile_rel(task: TaskSpec) -> str:
    return f"{_app_root(task)}/{task.version}/{task.os_version}/Dockerfile"


def _test_rel(task: TaskSpec) -> str:
    return f"{_app_root(task)}/tests/test.sh"


def _push_url() -> tuple[str, str]:
    token = os.environ.get("GITCODE_TOKEN", "").strip()
    if not token:
        return "", ""
    push_repo = normalize_repo(os.environ.get("GITCODE_FORK_REPO", ""))
    if not push_repo:
        bot = os.environ.get("GITCODE_BOT_USERNAME", "").strip()
        if bot:
            push_repo = f"{bot}/openeuler-docker-images"
    if not push_repo:
        push_repo = DEFAULT_TARGET_REPO
    return f"https://oauth2:{token}@gitcode.com/{push_repo}.git", push_repo


def _build_prompt(
    *,
    task: TaskSpec,
    dockerfile_text: str,
    test_script_text: str,
    session: dict,
    supporting: list[supporting_files.SupportingFile],
    mode: str,
    arch: str,
    findings: list[str] | None,
) -> str:
    prompt = Path(agent_prompt_file("image-creator")).read_text(encoding="utf-8")
    contract = {
        "mode": mode,
        "arch": arch,
        "app": task.app,
        "domain": task.domain,
        "version": task.version,
        "os_version": task.os_version,
        "dockerfile_path": _dockerfile_rel(task),
        "test_script_path": _test_rel(task),
        "source_url": task.source_url,
        "output_fields": ["dockerfile", "test_script"]
        + (["supporting_files"] if supporting else []),
        "supporting_files": [item.path for item in supporting],
    }
    prompt += (
        f"\n\n## Container replay mode ({mode}, {arch})\n\n"
        + _MODE_LEADS[mode]
        + "\n\n## Immutable replay contract\n\n"
        + json.dumps(contract, indent=2, ensure_ascii=False)
        + "\n\n"
        + build_policy()
        + "\n\n## Current Dockerfile\n\n```dockerfile\n"
        + dockerfile_text.rstrip()
        + "\n```\n"
    )
    if task.scenario == "oe-upgrade":
        prompt += (
            "\n## openEuler upgrade replay constraints\n\n"
            f"- 目标 openEuler 版本：`{task.os_version}`\n"
            "- 这是场景三存量应用升级的容器重放：保留应用版本、上游来源和既有测试语义，"
            "只修复在目标 openEuler 或当前架构容器中暴露的构建/依赖/架构问题。\n"
            "- Dockerfile 必须仍然使用目标 openEuler 基础镜像，不要回退到旧版本。\n"
            "- 只返回 Dockerfile、必要的 tests/test.sh 修复和已声明的支持文件更新。\n"
        )
    if test_script_text.strip():
        prompt += (
            "\n## Current tests/test.sh\n\n```bash\n"
            + test_script_text.rstrip()
            + "\n```\n"
        )
    else:
        prompt += "\n## Current tests/test.sh\n\n（当前没有 tests/test.sh）\n"
    prompt += supporting_files.render_prompt(supporting)
    prompt += (
        "\n## tests/test.sh CI contract\n\n"
        "Upstream CI (KunpengTest) executes `tests/test.sh` in a fresh "
        "container with `docker run --entrypoint bash <image> test.sh`, so "
        "the image ENTRYPOINT is bypassed. Service tests must start the "
        "application themselves in the background (using the image "
        "entrypoint or server command from the Dockerfile), wait for "
        "readiness with a bounded loop, and stop it in a cleanup trap. "
        "Test scripts must not invoke Docker commands.\n\n"
        + KUNPENG_TEST_CONTRACT_RULES.rstrip()
        + "\n"
    )
    prompt += container_verification_section(
        staging=Path(session["staging"]),
        container=str(session["container"]),
        output_dockerfile=Path(session["output_dockerfile"]),
        build_log=Path(session["build_log"]),
        arch=arch,
        mode="replay" if mode == "replay" else "generate",
        os_version=task.os_version,
    )
    if findings:
        prompt += (
            "\n## Findings to resolve\n\n"
            "上一轮未通过确定性校验，逐条修正后重新返回完整文件：\n"
            + json.dumps(findings, indent=2, ensure_ascii=False)
            + "\n"
        )
    prompt += (
        "\n## Final response contract\n\n"
        "最终响应必须恰好是一个 JSON 对象，包含以下键："
        "success(bool)、dockerfile(str，完整 Dockerfile 文本)、"
        "test_script(str 或 null)、summary(str)、"
        "error(null 或 str)"
        + (
            "、supporting_files(list，逐个辅助文件的审计结论)"
            if supporting
            else ""
        )
        + "。不得修改工作区文件；只返回 JSON。\n"
    )
    return prompt


def _review_candidate(
    *,
    task: TaskSpec,
    supporting: list[supporting_files.SupportingFile],
    candidate: str,
    payload: dict,
) -> CandidateReview:
    if task.scenario == "oe-upgrade":
        stripped = (candidate or "").strip()
        findings: list[str] = []
        if not stripped:
            findings.append("生成的 Dockerfile 为空")
        else:
            if re.search(r"(?im)^\s*FROM\s+\S+", stripped) is None:
                findings.append("生成的 Dockerfile 缺少 FROM 指令")
            if f"openeuler/openeuler:{task.os_version}" not in stripped:
                findings.append(
                    f"Dockerfile 必须使用目标 openEuler 基础镜像 {task.os_version}"
                )
    else:
        findings = version_upgrade.check_dockerfile(candidate, task.version)
    findings += supporting_files.deterministic_findings(supporting)
    review_findings, updates = supporting_files.validate(supporting, payload)
    findings += review_findings
    script = payload.get("test_script")
    repaired_script: str | None = None
    if isinstance(script, str) and script.strip():
        findings += validate_test_script(script)
        repaired_script = script
    return CandidateReview(
        findings=findings,
        test_script=repaired_script,
        supporting_updates=updates,
    )


def _reject(payload: dict) -> None:
    reason = (
        payload.get("error")
        or payload.get("summary")
        or "Agent 无法证明该架构可构建"
    )
    raise ReplayRejectedError(str(reason), payload)


def run(
    *,
    workspace: Path,
    task_spec_path: Path,
    base_sha: str,
    architecture: str,
    mode: str,
    patch_out: Path,
    report_dir: Path,
    branch: str = "",
    push: bool = False,
    instructions: str = "",
) -> int:
    repo = Path(workspace)
    task = TaskSpec.from_json(Path(task_spec_path).read_text(encoding="utf-8"))
    if mode not in _MODE_LEADS:
        raise SystemExit(f"unsupported replay mode: {mode}")
    if architecture not in {"x86_64", "aarch64"}:
        raise SystemExit(f"unsupported architecture: {architecture}")

    head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    if head != base_sha:
        raise SystemExit(
            f"workspace HEAD {head} does not match base SHA {base_sha}"
        )
    branch = branch.strip() or (
        f"{task.branch}-{os.environ.get('GITHUB_RUN_ID', 'local')}"
    )

    _git(repo, "checkout", "-B", branch)
    if _git(repo, "status", "--porcelain").stdout.strip():
        _stage_worktree(repo)
        _git(
            repo,
            "-c",
            "user.name=" + os.environ.get("GIT_COMMIT_NAME", "github-actions[bot]"),
            "-c",
            "user.email="
            + os.environ.get(
                "GIT_COMMIT_EMAIL",
                "github-actions[bot]@users.noreply.github.com",
            ),
            "commit",
            "-m",
            with_ai_coauthor(
                f"chore: stage {task.app} {task.version} on openEuler "
                f"{task.os_version}"
            ),
        )

    dockerfile_path = repo / _dockerfile_rel(task)
    test_path = repo / _test_rel(task)
    if not dockerfile_path.is_file():
        raise SystemExit(f"missing generated Dockerfile: {_dockerfile_rel(task)}")
    dockerfile_text = dockerfile_path.read_text(encoding="utf-8")
    test_script_text = (
        test_path.read_text(encoding="utf-8") if test_path.is_file() else ""
    )
    supporting = supporting_files.collect(dockerfile_path.parent, dockerfile_text)

    root = (
        repo
        / ".oe-scratch"
        / "phase1-replay"
        / f"{task.app}-{task.version}-{task.os_version}"
    )
    shutil.rmtree(root, ignore_errors=True)
    staging = root / "context"
    shutil.copytree(dockerfile_path.parent, staging)
    container = (
        "oe-phase1-replay-"
        + re.sub(r"[^a-z0-9_.-]", "-", task.app.lower())
        + "-"
        + os.environ.get("GITHUB_RUN_ID", "local")
    )
    session = {
        "staging": staging,
        "container": container,
        "output_dockerfile": root / "final-Dockerfile",
        "build_log": root / "build-log.md",
        "arch": architecture,
    }

    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"replay-{architecture}.json"
    log_stage(
        "phase1-replay",
        f"{task.app}: {mode} arch={architecture} branch={branch}",
    )

    def prompt_builder(*, findings: list[str] | None) -> str:
        extra = "\n\n" + instructions.strip() if instructions.strip() else ""
        return (
            _build_prompt(
                task=task,
                dockerfile_text=dockerfile_text,
                test_script_text=test_script_text,
                session=session,
                supporting=supporting,
                mode=mode,
                arch=architecture,
                findings=findings,
            )
            + extra
        )

    try:
        outcome = run_container_rounds(
            repo_dir=repo,
            task=task,
            dockerfile_text=dockerfile_text,
            test_script_text=test_script_text,
            evidence={},
            instructions=instructions,
            session=session,
            mode=mode,
            arch=architecture,
            supporting=supporting,
            upstream_evidence_payload=None,
            prompt_builder=prompt_builder,
            review_candidate=lambda candidate, payload: _review_candidate(
                task=task,
                supporting=supporting,
                candidate=candidate,
                payload=payload,
            ),
            role=REPLAY_AGENT_ROLE,
            required_keys=REPLAY_REQUIRED_KEYS,
            max_rounds=MAX_REPLAY_ROUNDS,
            timeout=REPLAY_TIMEOUT_SECONDS,
            log_scope="phase1-replay",
            unavailable_handler=_reject,
        )
    except ContainerReplayError as error:
        report_path.write_text(
            json.dumps(
                {
                    "status": "failed",
                    "mode": mode,
                    "architecture": architecture,
                    "findings": error.findings,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        raise

    dockerfile_path.write_text(
        outcome.dockerfile.rstrip() + "\n", encoding="utf-8"
    )
    for changed in supporting_files.apply_updates(
        dockerfile_path.parent, dict(outcome.supporting_updates)
    ):
        log_stage("phase1-replay", f"{task.app}: updated {changed.name}")
    if outcome.test_script is not None:
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text(
            outcome.test_script.rstrip() + "\n", encoding="utf-8"
        )
        test_path.chmod(0o755)

    push_url, push_repo = _push_url() if push else ("", "")
    message = (
        f"fix: replay {task.app} {task.version} on {architecture}"
        if mode == "replay" or task.scenario == "oe-upgrade"
        else f"feat: add {task.app} {task.version} on openEuler "
        f"{task.os_version}"
    )
    committed = commit_and_push_branch(
        repo_dir=repo,
        branch=branch,
        message=message,
        push_url=push_url,
        push=push,
    )

    changed = [
        line
        for line in _git(
            repo, "diff", "--name-only", "--binary", base_sha
        ).stdout.splitlines()
        if line.strip()
    ]
    patch_out = Path(patch_out)
    patch_out.parent.mkdir(parents=True, exist_ok=True)
    patch = subprocess.run(
        [
            "git",
            "diff",
            "--binary",
            "--full-index",
            base_sha,
            "--",
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    ).stdout
    if not patch:
        raise SystemExit("replay produced no changes for the candidate patch")
    patch_out.write_bytes(patch)

    report = {
        "status": "passed",
        "mode": mode,
        "architecture": architecture,
        "branch": branch,
        "push_repo": push_repo,
        "pushed": bool(push),
        "committed": committed,
        "changed_files": changed,
    }
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--task-spec", required=True, type=Path)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument(
        "--architecture", required=True, choices=("x86_64", "aarch64")
    )
    parser.add_argument(
        "--mode", required=True, choices=("generate", "replay")
    )
    parser.add_argument("--patch-out", required=True, type=Path)
    parser.add_argument("--report-dir", required=True, type=Path)
    parser.add_argument("--branch", default="")
    parser.add_argument("--push", action="store_true")
    parser.add_argument("--instructions", default="")
    parser.add_argument("--opencode", default="")
    args = parser.parse_args(argv)
    if args.opencode:
        os.environ.setdefault("OPENCODE_BIN", args.opencode)
    return run(
        workspace=args.workspace,
        task_spec_path=args.task_spec,
        base_sha=args.base_sha,
        architecture=args.architecture,
        mode=args.mode,
        patch_out=args.patch_out,
        report_dir=args.report_dir,
        branch=args.branch,
        push=args.push,
        instructions=args.instructions,
    )


if __name__ == "__main__":
    raise SystemExit(main())
