#!/usr/bin/env python3
"""在标题 OS 验证通过后，批量生成其他受支持 openEuler 版本的 Dockerfile。

流程：
1. 读取标题 OS 的 task-spec（app/domain/version/os_version/source_url/evidence）；
2. 从 ``config/supported-os.yml`` 取出除标题 OS 外的受支持版本；
3. 逐个 OS 调用升级 Agent 生成 Dockerfile，确定性落盘并推送独立分支
   ``auto/version-update/<app>/<version>-<os_tag>``；
4. 某个 OS 的生成失败只记录结果，不影响其他 OS；成功生成的 OS 交给
   后续单轮双架构验证与 PR 步骤。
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

from scripts.harness import upgrade_apply  # noqa: E402
from scripts.lib import (  # noqa: E402
    ai_provider,
    app_notes,
    supporting_files,
    upstream_evidence,
    version_upgrade,
)
from scripts.lib.agent_runtime import run_agent  # noqa: E402
from scripts.lib.ci_gitcode_api import find_any_pr_by_head_branch  # noqa: E402
from scripts.lib.pr_template import with_ai_coauthor  # noqa: E402
from scripts.lib.stage_common import log_stage, normalize_repo  # noqa: E402
from scripts.lib.supported_os import other_supported_os  # noqa: E402
from scripts.lib.task_spec import TaskSpec, _os_tag  # noqa: E402

DEFAULT_TARGET_REPO = "openeuler/openeuler-docker-images"
DEFAULT_TARGET_BRANCH = "master"


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _redact(text: str) -> str:
    return re.sub(r"oauth2:[^@]+@", "oauth2:***@", text)


def _git(repo_dir: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and completed.returncode != 0:
        detail = _redact((completed.stderr or completed.stdout or "").strip())
        raise RuntimeError(
            f"git {_redact(' '.join(args))} failed ({completed.returncode}): "
            f"{detail[:2000]}"
        )
    return completed


def _reset_branch(repo_dir: Path, branch: str, base_branch: str) -> None:
    checkout = _git(
        repo_dir,
        "checkout",
        "--force",
        "-B",
        branch,
        f"origin/{base_branch}",
        check=False,
    )
    if checkout.returncode != 0:
        _git(repo_dir, "checkout", "--force", "-B", branch, base_branch, check=False)
    _git(repo_dir, "reset", "--hard", f"origin/{base_branch}", check=False)
    _git(repo_dir, "clean", "-fd", check=False)


def _show_file(repo_dir: Path, ref: str, relative: str) -> str:
    return _git(repo_dir, "show", f"{ref}:{relative}").stdout


def _copy_primary_tests(
    repo_dir: Path, ref: str, app_rel: str, app_dir: Path
) -> list[str]:
    """标题 OS 分支新增的共享测试脚本，在其他 OS 分支缺失时补上。"""

    if (app_dir / "tests" / "test.sh").is_file():
        return []
    listing = _git(
        repo_dir,
        "ls-tree",
        "-r",
        "--name-only",
        ref,
        "--",
        f"{app_rel}/tests",
        check=False,
    )
    if listing.returncode != 0:
        return []
    copied: list[str] = []
    for relative in [line.strip() for line in listing.stdout.splitlines() if line.strip()]:
        target = repo_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        content = _git(repo_dir, "show", f"{ref}:{relative}").stdout
        target.write_text(content, encoding="utf-8")
        if relative.endswith(".sh"):
            target.chmod(0o755)
        copied.append(relative)
    return copied


def build_secondary_prompt(
    *,
    app: str,
    domain: str,
    version: str,
    target_os: str,
    primary_os: str,
    primary_dockerfile: str,
    plan: version_upgrade.UpgradePlan,
    old_dockerfile: str,
    item: dict,
    findings: list[str] | None = None,
    notes: app_notes.AppNotes | None = None,
    supporting: list[supporting_files.SupportingFile] | None = None,
) -> str:
    """组装面向某个 openEuler 版本的 Dockerfile 生成提示。"""

    prompt = upgrade_apply.build_dockerfile_prompt(
        app=app,
        domain=domain,
        plan=plan,
        item=item,
        old_dockerfile=old_dockerfile,
        findings=findings,
        session=None,
        notes=notes,
        supporting=supporting,
        arch="x86_64",
    )
    extra = (
        f"\n## 目标 openEuler 版本\n\n"
        f"本次生成的是 openEuler `{target_os}` 下版本 `{version}` 的 Dockerfile。"
        f"它需要在该 openEuler 版本上完成双架构原生构建与功能测试。"
        f"不要假设该版本与 `{primary_os}` 的软件包、仓库或工具链完全一致。\n"
    )
    if primary_dockerfile.strip():
        extra += (
            f"\n## 已验证的 openEuler `{primary_os}` Dockerfile（参考）\n\n"
            "下面这份 Dockerfile 已在另一个 openEuler 版本通过双架构验证，"
            "可作为上游下载地址、构建步骤和版本处理的参考；"
            "落到目标版本时，按目标 openEuler 的实际依赖与仓库做必要调整：\n\n"
            f"```dockerfile\n{primary_dockerfile.rstrip()}\n```\n"
        )
    marker = "\n## Final response contract"
    if marker in prompt:
        prompt = prompt.replace(marker, extra + marker, 1)
    else:
        prompt += extra
    return prompt


def generate_dockerfile_for_os(
    *,
    repo_dir: Path,
    app: str,
    domain: str,
    version: str,
    target_os: str,
    primary_os: str,
    primary_dockerfile: str,
    plan: version_upgrade.UpgradePlan,
    evidence: dict,
    source_url: str,
) -> tuple[str, dict[str, str], str, str]:
    """调用升级 Agent 为单个 openEuler 版本生成 Dockerfile。"""

    api_key = ai_provider.api_key()
    executable = os.environ.get("OPENCODE_BIN") or shutil.which("opencode")
    if not api_key or not executable:
        raise version_upgrade.UpgradeError(
            f"{app}: 缺少 AI 凭证/opencode，无法为 {target_os} 生成 Dockerfile"
        )
    old_dockerfile = version_upgrade.rewrite_base_os(
        (plan.src_dir / "Dockerfile").read_text(encoding="utf-8"),
        plan.src_dir.name,
        plan.os_version,
    )
    supporting = supporting_files.collect(plan.src_dir, old_dockerfile)
    notes = app_notes.load(app)
    item = {
        "app": app,
        "domain": domain,
        "version": version,
        "os_version": plan.os_version,
        "source_url": source_url,
        "evidence": evidence,
    }
    findings: list[str] = []
    for round_no in range(upgrade_apply.MAX_DOCKERFILE_ROUNDS):
        prompt = build_secondary_prompt(
            app=app,
            domain=domain,
            version=version,
            target_os=plan.os_version,
            primary_os=primary_os,
            primary_dockerfile=primary_dockerfile,
            plan=plan,
            old_dockerfile=old_dockerfile,
            item=item,
            findings=findings or None,
            notes=notes,
            supporting=supporting,
        )
        log_stage(
            "upgrade-other-os",
            f"{app}: dockerfile agent round {round_no + 1} os={plan.os_version}",
        )
        result = run_agent(
            executable=Path(executable),
            role=upgrade_apply.DOCKERFILE_AGENT_ROLE,
            prompt=prompt,
            workspace=repo_dir,
            api_key=api_key,
            required_keys=upgrade_apply.DOCKERFILE_REQUIRED_KEYS,
            timeout=app_notes.generate_timeout_seconds(notes),
        )
        payload = result.payload if isinstance(result.payload, dict) else {}
        candidate = payload.get("dockerfile")
        if not isinstance(candidate, str):
            candidate = ""
        if not candidate.strip():
            findings = ["Agent 未返回非空的 dockerfile 字符串"]
            continue
        patch = payload.get("aarch64_patch")
        if not isinstance(patch, str):
            patch = ""
        findings = version_upgrade.check_dockerfile(candidate, version, patch)
        findings += supporting_files.deterministic_findings(
            supporting,
            old_version=plan.old_version,
            new_version=version,
        )
        review_findings, updates = supporting_files.validate(supporting, payload)
        findings += review_findings
        if not findings:
            install_mode = upstream_evidence.resolved_install_mode(
                {
                    "install_mode": payload.get("install_mode"),
                    "evidence": evidence,
                }
            )
            return candidate, updates, install_mode, patch
        log_stage("upgrade-other-os", f"{app}: {plan.os_version} findings={findings}")
    raise version_upgrade.UpgradeError(
        f"{app}: {plan.os_version} 的 Dockerfile 未通过校验：{'；'.join(findings)}"
    )


def _result_payload(
    *,
    app: str,
    os_version: str,
    status: str,
    reason: str = "",
    issue_number: int = 0,
) -> dict[str, object]:
    return {
        "app": app,
        "os_version": os_version,
        "status": status,
        "reason": reason,
        "issue_number": issue_number,
    }


def _write_result(results_dir: Path, result: dict[str, object]) -> None:
    results_dir.mkdir(parents=True, exist_ok=True)
    tag = _os_tag(str(result.get("os_version") or ""))
    name = f"{result.get('app')}-{tag}.json"
    (results_dir / name).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _append_step_summary(lines: list[str]) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if not summary_path or not lines:
        return
    with open(summary_path, "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def run(
    *,
    task_spec_path: Path,
    repo_dir: Path,
    output_dir: Path,
    supported_os_file: str | Path | None,
    primary_branch: str,
    primary_push_repo: str,
    base_branch: str = DEFAULT_TARGET_BRANCH,
    test_status: str = "existing",
    issue_number: int = 0,
) -> dict[str, object]:
    raw = json.loads(task_spec_path.read_text(encoding="utf-8"))
    app = str(raw["app"])
    domain = str(raw["domain"])
    version = str(raw["version"])
    primary_os = version_upgrade.normalize_os_name(
        repo_dir / domain / app, str(raw["os_version"])
    )
    evidence = raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}
    source_url = str(raw.get("source_url") or "")

    target_repo = normalize_repo(_env("TARGET_REPO", DEFAULT_TARGET_REPO)) or DEFAULT_TARGET_REPO
    push_repo = normalize_repo(_env("GITCODE_FORK_REPO")) or target_repo
    token = _env("GITCODE_TOKEN")
    commit_name = _env("GIT_COMMIT_NAME", "github-actions[bot]")
    commit_email = _env(
        "GIT_COMMIT_EMAIL", "github-actions[bot]@users.noreply.github.com"
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir = output_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    configured_os = raw.get("os_versions")
    if isinstance(configured_os, list) and configured_os:
        normalized_os = [
            version_upgrade.normalize_os_name(
                repo_dir / domain / app, str(value)
            )
            for value in configured_os
        ]
        secondary_os = []
        seen_os: set[str] = set()
        for value in normalized_os:
            key = value.casefold()
            if key == primary_os.casefold() or key in seen_os:
                continue
            seen_os.add(key)
            secondary_os.append(value)
    else:
        secondary_os = other_supported_os(primary_os, supported_os_file)
    summary_lines = [f"### {app} {version} openEuler 版本生成", ""]
    matrix: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []

    if not secondary_os:
        _emit_output(matrix=[], count=0)
        return {"matrix": [], "count": 0, "skipped": []}

    primary_repo = normalize_repo(primary_push_repo) or push_repo
    primary_url = f"https://oauth2:{token}@gitcode.com/{primary_repo}.git"
    primary_ref = f"refs/remotes/upgrade-primary/{primary_branch}"
    primary_dockerfile = ""
    try:
        _git(
            repo_dir,
            "fetch",
            "--no-tags",
            primary_url,
            f"+refs/heads/{primary_branch}:{primary_ref}",
        )
        primary_dockerfile = _show_file(
            repo_dir,
            primary_ref,
            f"{domain}/{app}/{version}/{primary_os}/Dockerfile",
        )
    except Exception as error:  # noqa: BLE001 - 单个基础设施失败不阻塞主流程，但记录原因
        reason = f"无法读取已验证的 {primary_os} Dockerfile：{error}"
        for target_os in secondary_os:
            result = _result_payload(
                app=app,
                os_version=target_os,
                status="generation-failed",
                reason=_redact(reason)[:500],
                issue_number=issue_number,
            )
            _write_result(results_dir, result)
            skipped.append(result)
            summary_lines.append(f"- `{target_os}`：Dockerfile 生成未执行")
        _append_step_summary(summary_lines)
        _emit_output(matrix=[], count=0)
        return {"matrix": [], "count": 0, "skipped": skipped}

    for raw_target_os in secondary_os:
        target_os = version_upgrade.normalize_os_name(
            repo_dir / domain / app, raw_target_os
        )
        os_tag = _os_tag(target_os)
        branch = f"auto/version-update/{app}/{version}-{os_tag}"
        result: dict[str, object] | None = None
        try:
            if token:
                existing_pr = find_any_pr_by_head_branch(
                    target_repo, branch, token, open_only=True
                )
                if existing_pr:
                    result = _result_payload(
                        app=app,
                        os_version=target_os,
                        status="open-pr-exists",
                        reason=f"已有 open PR（{branch}）",
                        issue_number=issue_number,
                    )
                    _write_result(results_dir, result)
                    skipped.append(result)
                    summary_lines.append(
                        f"- `{target_os}`：已有进行中的 PR，跳过"
                    )
                    continue

            _reset_branch(repo_dir, branch, base_branch)
            app_dir = repo_dir / domain / app
            if not app_dir.is_dir():
                raise version_upgrade.UpgradeError(
                    f"目标仓里没有 {domain}/{app}"
                )
            if version_upgrade.version_os_dockerfile(
                app_dir, version, target_os
            ) is not None:
                result = _result_payload(
                    app=app,
                    os_version=target_os,
                    status="target-exists",
                    reason=f"目标目录 {version}/{target_os} 已存在",
                    issue_number=issue_number,
                )
                _write_result(results_dir, result)
                skipped.append(result)
                summary_lines.append(
                    f"- `{target_os}`：目标目录已存在，跳过"
                )
                continue

            plan = version_upgrade.plan_upgrade_for_os(
                app_dir, version, target_os
            )
            (
                dockerfile_text,
                supporting_updates,
                install_mode,
                aarch64_patch,
            ) = generate_dockerfile_for_os(
                repo_dir=repo_dir,
                app=app,
                domain=domain,
                version=version,
                target_os=plan.os_version,
                primary_os=primary_os,
                primary_dockerfile=primary_dockerfile,
                plan=plan,
                evidence=evidence,
                source_url=source_url,
            )
            upgrade_apply._reset_workspace(repo_dir)
            version_upgrade.apply_upgrade(
                app_dir,
                plan,
                version,
                dockerfile_text,
                supporting_files=supporting_updates,
                aarch64_patch=aarch64_patch,
                match_version=version,
            )
            _copy_primary_tests(
                repo_dir,
                primary_ref,
                f"{domain}/{app}",
                app_dir,
            )

            app_rel = app_dir.relative_to(repo_dir).as_posix()
            _git(repo_dir, "add", "-A", app_rel)
            status = _git(repo_dir, "status", "--porcelain", "--", app_rel)
            if not status.stdout.strip():
                raise version_upgrade.UpgradeError(
                    f"{app}: {target_os} 生成后没有任何文件改动"
                )
            _git(
                repo_dir,
                "-c",
                f"user.name={commit_name}",
                "-c",
                f"user.email={commit_email}",
                "commit",
                "-m",
                with_ai_coauthor(f"feat: upgrade {app} to {version}"),
            )
            push_url = f"https://oauth2:{token}@gitcode.com/{push_repo}.git"
            _git(
                repo_dir,
                "push",
                push_url,
                f"+refs/heads/{branch}:refs/heads/{branch}",
            )

            item = {
                "app": app,
                "domain": domain,
                "version": version,
                "os_version": target_os,
                "source_url": source_url,
                "evidence": evidence,
                "install_mode": install_mode,
                "test_status": test_status,
            }
            task = TaskSpec(
                app=app,
                version=version,
                os_version=target_os,
                domain=domain,
                source_url=source_url,
                scenario="version-update",
            )
            task_payload = json.loads(task.to_json())
            task_payload["evidence"] = evidence
            task_payload["install_mode"] = install_mode
            os_dir = output_dir / target_os
            os_dir.mkdir(parents=True, exist_ok=True)
            (os_dir / "task-spec.json").write_text(
                json.dumps(task_payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            (os_dir / "item.json").write_text(
                json.dumps(item, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            matrix.append(
                {
                    "app": app,
                    "domain": domain,
                    "version": version,
                    "os_version": target_os,
                    "os_tag": os_tag,
                    "branch": branch,
                    "push_repo": push_repo,
                    "test_status": test_status,
                }
            )
            summary_lines.append(f"- `{target_os}`：已推送分支，等待验证")
            log_stage(
                "upgrade-other-os",
                f"{app}: {target_os} generated branch={branch}",
            )
        except Exception as error:  # noqa: BLE001 - 单个 OS 失败不影响其他 OS
            _git(repo_dir, "reset", "--hard", f"origin/{base_branch}", check=False)
            _git(repo_dir, "clean", "-fd", check=False)
            result = _result_payload(
                app=app,
                os_version=target_os,
                status="generation-failed",
                reason=_redact(f"{type(error).__name__}: {error}")[:500],
                issue_number=issue_number,
            )
            _write_result(results_dir, result)
            skipped.append(result)
            summary_lines.append(f"- `{target_os}`：Dockerfile 生成失败，跳过")
            log_stage(
                "upgrade-other-os",
                f"{app}: {target_os} generation failed: {type(error).__name__}: {error}",
            )

    _append_step_summary(summary_lines)
    output = {"matrix": matrix, "count": len(matrix), "skipped": skipped}
    _emit_output(matrix=matrix, count=len(matrix))
    return output


def _emit_output(*, matrix: list[dict[str, str]], count: int) -> None:
    payload = json.dumps({"include": matrix}, ensure_ascii=False, separators=(",", ":"))
    github_output = os.environ.get("GITHUB_OUTPUT", "")
    values = {"matrix": payload, "count": str(count)}
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            for key, value in values.items():
                handle.write(f"{key}={value}\n")
    else:
        for key, value in values.items():
            print(f"{key}={value}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-spec", required=True, type=Path)
    parser.add_argument(
        "--repo",
        default=os.environ.get("SOURCE_REPO_DIR", os.path.join(PROJECT_ROOT, "source-repo")),
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--supported-os-file", default="")
    parser.add_argument("--primary-branch", required=True)
    parser.add_argument("--primary-push-repo", default="")
    parser.add_argument("--base-branch", default=DEFAULT_TARGET_BRANCH)
    parser.add_argument("--test-status", default="existing")
    parser.add_argument("--issue-number", type=int, default=0)
    parser.add_argument("--github-output", default="")
    args = parser.parse_args()
    if args.github_output:
        os.environ["GITHUB_OUTPUT"] = args.github_output
    run(
        task_spec_path=args.task_spec,
        repo_dir=Path(args.repo),
        output_dir=args.output_dir,
        supported_os_file=args.supported_os_file or None,
        primary_branch=args.primary_branch,
        primary_push_repo=args.primary_push_repo,
        base_branch=args.base_branch,
        test_status=args.test_status,
        issue_number=args.issue_number,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
