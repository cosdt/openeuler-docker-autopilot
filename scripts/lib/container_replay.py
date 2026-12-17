"""Shared container replay loop for image and upgrade agents.

Both scenarios follow the same pattern: give the agent a staging copy of the
version directory, let it replay the Dockerfile command by command in a live
container, fix failures in place, and return the final file contents.  The
deterministic checks are scenario specific and injected by the caller.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

from scripts.lib import ai_provider
from scripts.lib.agent_runtime import run_agent
from scripts.lib.pr_template import with_ai_coauthor
from scripts.lib.stage_common import log_stage

_SUPPORTED_ARCHES = ("x86_64", "aarch64")


class ContainerReplayError(RuntimeError):
    """The agent could not produce a candidate that passes the checks."""

    def __init__(self, findings: list[str]) -> None:
        self.findings = list(findings)
        super().__init__("；".join(self.findings))


class ReplayRejectedError(ContainerReplayError):
    """The agent explicitly reported the architecture cannot be built."""

    def __init__(self, reason: str, payload: Mapping[str, object]) -> None:
        self.reason = reason
        self.payload = dict(payload)
        super().__init__([reason])


@dataclass(frozen=True)
class CandidateReview:
    findings: list[str]
    test_script: str | None = None
    supporting_updates: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ReplayOutcome:
    dockerfile: str
    test_script: str | None
    supporting_updates: Mapping[str, str]
    payload: Mapping[str, object]


def detect_arch() -> str:
    """Return the native architecture of the current runner."""

    machine = platform.machine().lower()
    return "aarch64" if machine in {"aarch64", "arm64"} else "x86_64"


def validate_arch(value: str) -> str:
    arch = (value or "").strip().lower() or detect_arch()
    if arch not in _SUPPORTED_ARCHES:
        raise ValueError(f"unsupported architecture: {arch}")
    return arch


def dockerfile_relative(task: object) -> str:
    return (
        f"{getattr(task, 'domain')}/{getattr(task, 'app')}/"
        f"{getattr(task, 'version')}/{getattr(task, 'os_version')}/Dockerfile"
    )


def read_agent_file(path: Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def reset_workspace(repo_dir: Path) -> None:
    """Drop everything the agent wrote except the explicit output file."""

    _git(repo_dir, "checkout", "--", ".", check=False)
    _git(repo_dir, "clean", "-fd", check=False)


def validate_test_script(script: str) -> list[str]:
    """Validate the shared test entrypoint without running it.

    Scenario one delivers ``tests/test.sh`` into the target repository, where
    the CI runs it through KunpengTest. Only checking the shebang and
    ``bash -n`` lets a script pass here and then fail the target CI (a
    ``set -euo pipefail`` first line is enough to be rejected), so the same
    static contract the CI enforces is applied before delivery.
    """

    findings: list[str] = []
    stripped = script.strip()
    if not stripped:
        findings.append("test_script 为空")
        return findings
    if not stripped.startswith("#!"):
        findings.append("test_script 缺少 shebang")
    bash = shutil.which("bash")
    if bash:
        completed = subprocess.run(
            [bash, "-n"],
            input=script,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            findings.append(f"test_script 不是合法 Bash：{detail[:500]}")
    findings.extend(_kunpeng_contract_findings(script))
    return findings


def _kunpeng_contract_findings(script: str) -> list[str]:
    """Static KunpengTest findings for an in-memory script.

    ``check_test_script`` reads a real path (and, on Linux, the executable
    bit), so the script is written to a temporary ``test.sh`` that already
    carries the mode it will have after delivery.
    """

    from scripts.lib.kunpeng_test_contract import check_test_script

    try:
        with tempfile.TemporaryDirectory(prefix="kunpeng-contract-") as tmp:
            path = Path(tmp) / "test.sh"
            path.write_text(script, encoding="utf-8", newline="\n")
            path.chmod(0o755)
            return [
                f"{finding.get('code', 'kunpeng')}: {finding.get('message', '')}"
                for finding in check_test_script(path)
                if finding.get("code")
            ]
    except Exception as error:  # noqa: BLE001 - 契约检查失败不能吞掉交付
        return [f"kunpeng.contract_check_failed: {error}"]


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )
    if check and completed.returncode != 0:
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


def run_container_rounds(
    *,
    repo_dir: Path,
    task: object,
    dockerfile_text: str,
    test_script_text: str,
    evidence: Mapping[str, object],
    instructions: str,
    session: Mapping[str, object],
    mode: str,
    arch: str,
    supporting: list | None,
    upstream_evidence_payload: Mapping[str, object] | None,
    prompt_builder: Callable[..., str],
    review_candidate: Callable[[str, Mapping[str, object]], CandidateReview],
    role: str,
    required_keys: tuple[str, ...],
    max_rounds: int = 2,
    timeout: int = 3600,
    log_scope: str = "container-replay",
    unavailable_handler: Callable[[Mapping[str, object]], None] | None = None,
) -> ReplayOutcome:
    """Run bounded agent rounds until the candidate passes the caller checks."""

    api_key = ai_provider.api_key()
    executable = os.environ.get("OPENCODE_BIN") or shutil.which("opencode")
    if not api_key or not executable:
        raise ContainerReplayError(
            [f"{getattr(task, 'app')}: 缺少 AI 凭证/opencode，无法执行容器重放"]
        )
    output_dockerfile = Path(session["output_dockerfile"])
    findings: list[str] = []
    for round_no in range(max_rounds):
        prompt = prompt_builder(findings=findings or None)
        log_stage(
            log_scope,
            f"{getattr(task, 'app')}: {mode} agent round {round_no + 1}",
        )
        agent_error: Exception | None = None
        result = None
        try:
            result = run_agent(
                executable=Path(executable),
                role=role,
                prompt=prompt,
                workspace=repo_dir,
                api_key=api_key,
                required_keys=required_keys,
                timeout=timeout,
            )
        except Exception as error:  # noqa: BLE001 - 落盘产物优先于退出码
            agent_error = error
            log_stage(
                log_scope,
                f"{getattr(task, 'app')}: agent 异常 "
                f"{type(error).__name__}: {error}",
            )
        finally:
            written = read_agent_file(output_dockerfile)
            reset_workspace(Path(repo_dir))

        payload = dict(result.payload) if result is not None else {}
        if (
            mode == "replay"
            and payload.get("success") is False
            and unavailable_handler is not None
        ):
            unavailable_handler(payload)
        candidate = written or payload.get("dockerfile")
        if not isinstance(candidate, str) or not candidate.strip():
            findings = [
                str(payload.get("error") or "")
                or (
                    "Agent 异常且未落盘 Dockerfile："
                    f"{type(agent_error).__name__}: {agent_error}"
                    if agent_error is not None
                    else "Agent 未返回非空的 dockerfile 字符串"
                )
            ]
            log_stage(log_scope, f"{getattr(task, 'app')}: findings={findings}")
            continue
        if agent_error is not None:
            log_stage(
                log_scope,
                f"{getattr(task, 'app')}: agent 未正常结束，"
                "但容器内已落盘 Dockerfile，继续采用",
            )
        review = review_candidate(candidate, payload)
        findings = list(review.findings)
        if not findings:
            return ReplayOutcome(
                dockerfile=candidate,
                test_script=review.test_script,
                supporting_updates=review.supporting_updates,
                payload=payload,
            )
        log_stage(log_scope, f"{getattr(task, 'app')}: findings={findings}")

    raise ContainerReplayError(findings or ["容器重放未产生可用候选"])


_SCRATCH_DIR = ".oe-scratch"


def stage_worktree(repo: Path) -> None:
    """把工作树改动加入索引，但不碰 Agent 的 scratch 目录。

    pathspec 魔法（``:(exclude).oe-scratch``）在 scratch 不存在或已被跟踪后
    又删除时会直接失败，把整条交付链路拖死。改用本仓库的
    ``.git/info/exclude``：只影响本机工作树、不会被提交，也不依赖路径是否存在。
    """
    exclude = Path(repo) / ".git" / "info" / "exclude"
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        text = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
        if f"{_SCRATCH_DIR}/" not in text:
            with exclude.open("a", encoding="utf-8") as handle:
                handle.write(f"\n{_SCRATCH_DIR}/\n")
    except OSError:
        # 只读 .git 不阻断交付：下面的 rm --cached 仍能兜底。
        pass
    _git(repo, "add", "--all", "--", ".")
    _git(repo, "rm", "--cached", "-r", "--ignore-unmatch", "--", _SCRATCH_DIR)


def commit_and_push_branch(
    *,
    repo_dir: Path,
    branch: str,
    message: str,
    push_url: str = "",
    push: bool = False,
    commit_name: str = "",
    commit_email: str = "",
) -> bool:
    """Commit the staged worktree and optionally push the branch.

    Returns True when a commit was created.
    """

    repo = Path(repo_dir)
    if _git(repo, "status", "--porcelain").stdout.strip():
        name = commit_name or os.environ.get(
            "GIT_COMMIT_NAME", "github-actions[bot]"
        )
        email = commit_email or os.environ.get(
            "GIT_COMMIT_EMAIL",
            "github-actions[bot]@users.noreply.github.com",
        )
        stage_worktree(repo)
        _git(
            repo,
            "-c",
            f"user.name={name}",
            "-c",
            f"user.email={email}",
            "commit",
            "-m",
            with_ai_coauthor(message),
        )
        committed = True
    else:
        committed = False
    if push:
        if not push_url:
            raise ContainerReplayError(["推送分支时缺少目标仓库 URL"])
        try:
            _git(
                repo,
                "push",
                push_url,
                f"+refs/heads/{branch}:refs/heads/{branch}",
            )
        except subprocess.CalledProcessError as error:
            detail = (error.stderr or error.stdout or "").strip()
            raise ContainerReplayError(
                [redact_token(detail or str(error))]
            ) from None
    return committed


def redact_token(text: str) -> str:
    return re.sub(r"oauth2:[^@]+@", "oauth2:***@", text)
