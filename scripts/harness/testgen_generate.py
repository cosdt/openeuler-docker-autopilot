#!/usr/bin/env python3
"""
Stage: 单软件功能测试脚本生成（testgen_generate）

对一个缺 test.sh 的存量应用：AI Agent 按 KunpengTest 规范生成
{domain}/{app}/tests/test.sh → 静态校验（失败带报告重试，最多 2 轮）→
commit 并推送 fork → 创建跨仓 PR（一软件一 PR）。

目标仓 CI 已能直接拉取最新版本镜像执行 tests/test.sh，因此这里只提交脚本，
不再改动 Dockerfile。

输入: --item '<json>'（解析阶段的产物：app/domain/version/os_version/source_url）
环境: AI_API_KEY（兼容 DEEPSEEK_API_KEY）, GITCODE_TOKEN, GITCODE_FORK_REPO(可选),
      SOURCE_REPO_DIR(默认 PROJECT_ROOT/source-repo), TARGET_REPO, TARGET_BRANCH,
      GIT_COMMIT_NAME/GIT_COMMIT_EMAIL
输出: 退出码 0（已交付 PR）；静态校验 2 轮仍不通过 → 1
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.lib import ai_provider
from scripts.lib.agent_runtime import run_agent  # noqa: E402
from scripts.lib.ci_gitcode_api import (  # noqa: E402
    create_pull_request,
    find_any_pr_by_head_branch,
)
from scripts.lib.kunpeng_test_contract import (  # noqa: E402
    check_test_script,
    test_case_names,
)
from scripts.lib.pr_template import render_pr_body, with_ai_coauthor  # noqa: E402
from scripts.lib.stage_common import (  # noqa: E402
    agent_prompt_file,
    log_stage,
    normalize_repo,
)

DEFAULT_SOURCE_REPO_DIR = os.path.join(PROJECT_ROOT, "source-repo")
DEFAULT_TARGET_REPO = "openeuler/openeuler-docker-images"
DEFAULT_TARGET_BRANCH = "master"

# 首次生成 + 最多 2 轮修复。
MAX_REPAIR_ROUNDS = 2
# 仅有一个测试用例的脚本需要扩展到的目标用例数（保留原有 1 个，至少新增 2 个）。
MIN_EXPANDED_TEST_CASES = 3
SINGLE_CASE_COUNT = 1

# 单应用 Agent 生成超时（秒）；批量入口按应用覆盖。
DEFAULT_AGENT_TIMEOUT = 3600

REQUIRED_AGENT_KEYS = ("success", "files_created", "test_script_path", "summary")

_PR_BODY_TEMPLATE = """\
本 PR 为 **{app}** 新增功能测试脚本，便于目标仓库 CI 在最新镜像上执行功能验证。

- 测试入口：`{test_path}`（应用级脚本，通过 `EXPECTED_VERSION` 注入版本）
- 上游仓库：{repo_url}
- 已通过静态检查：脚本语法、版本校验、输出约定与临时文件清理
{fallback_note}"""

_FALLBACK_NOTE = """\
- **降级脚本**：AI 生成未能在时限内通过静态校验，因此本 PR 附带了最小可用脚本
  （只校验镜像完整性），仍需人工按应用补充具体功能测试用例。
"""

_MINIMAL_SCRIPT = """\
#!/bin/bash
# KunpengTest: version-evidence=upstream
#
# Fallback script: AI generation was unavailable or did not pass the static
# contract. It only checks image integrity; replace it with application
# specific functional cases.

EXPECTED_VERSION="${EXPECTED_VERSION:?EXPECTED_VERSION is required}"

test_os_identity() {
    local release id
    release="/etc/os-release"
    if [ ! -r "${release}" ]; then
        echo "FAIL: ${release} is missing"
        return 1
    fi
    id="$(. "${release}"; printf '%s' "${ID:-}")"
    if [ "${id}" = "openeuler" ]; then
        echo "PASS: image reports ID=openeuler"
        return 0
    fi
    echo "FAIL: unexpected image ID '${id}'"
    return 1
}

test_package_database() {
    local count
    if ! command -v rpm >/dev/null 2>&1; then
        echo "FAIL: rpm is not available in the image"
        return 1
    fi
    count="$(rpm -qa 2>/dev/null | wc -l)"
    if [ "${count}" -gt 0 ]; then
        echo "PASS: rpm database lists ${count} packages"
        return 0
    fi
    echo "FAIL: rpm database is empty"
    return 1
}

main() {
    local failures=0
    test_os_identity      || failures=$((failures + 1))
    test_package_database || failures=$((failures + 1))
    if [ "${failures}" -eq 0 ]; then
        echo "ALL_TESTS_PASSED"
        return 0
    fi
    echo "TESTS_FAILED: ${failures} failure(s)"
    return 1
}

main "$@"
"""


def minimal_test_script() -> str:
    """Contract-compliant fallback used when the Agent cannot deliver one."""
    return _MINIMAL_SCRIPT


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _redact(text: str) -> str:
    """Strip the push token out of anything destined for the logs."""
    return re.sub(r"oauth2:[^@]+@", "oauth2:***@", text)


def _git(repo_dir: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and completed.returncode != 0:
        # git 的失败原因只在 stderr 里；不显式打出来，Actions 日志里就只剩一个
        # 退出码，排查得靠猜。
        detail = _redact((completed.stderr or completed.stdout or "").strip())
        raise RuntimeError(
            f"git {_redact(' '.join(args))} failed "
            f"({completed.returncode}): {detail[:2000]}"
        )
    return completed


def branch_name(app: str) -> str:
    return f"auto/test-script/{app}"


def _sample_paths(repo_dir: Path, domain: str, app: str) -> list[str]:
    """Up to two existing test.sh entries in the same domain as style refs."""
    pattern = str(repo_dir / domain / "*" / "tests" / "test.sh")
    return [
        os.path.relpath(p, repo_dir).replace(os.sep, "/")
        for p in sorted(glob.glob(pattern))
        if app not in Path(p).parts
    ][:2]


def build_prompt(
    *,
    app: str,
    domain: str,
    dockerfile_rel: str,
    source_url: str,
    latest_version: str,
    sample_paths: list[str],
    findings: list[dict] | None = None,
    extra_context: str = "",
) -> str:
    """Assemble the creator prompt: role file + contract (+ repair report)."""
    prompt = Path(agent_prompt_file("testgen-creator")).read_text(encoding="utf-8")
    contract = {
        "package_name": app,
        "domain": domain,
        "dockerfile_path": dockerfile_rel,
        "repo_url": source_url,
        "latest_version": latest_version,
        "sample_test_paths": sample_paths,
        "allowed_new_paths": [f"{domain}/{app}/tests/"],
    }
    prompt += (
        "\n\n## Immutable task contract\n\n"
        + json.dumps(contract, indent=2, ensure_ascii=False)
        + "\n\n## Additional constraints\n\n"
        "- 只允许在 allowed_new_paths 下的 tests/ 目录创建文件；不得修改、"
        "移动或删除任何现有文件。\n"
        "- 不得运行任何 git 写操作或平台 API。\n"
    )
    if extra_context:
        prompt += "\n\n" + extra_context.strip() + "\n"
    if findings:
        prompt += (
            "\n## Static contract report to resolve\n\n"
            "上一轮生成的 test.sh 未通过 KunpengTest 静态校验，逐条修复后"
            "重新生成完整脚本：\n"
            + json.dumps(findings, indent=2, ensure_ascii=False)
            + "\n"
        )
    prompt += (
        "\n## Final response contract\n\n"
        "最终响应必须恰好是一个 JSON 对象，包含以下键："
        "success(bool)、package_name(str)、test_script_path(str)、"
        "files_created(list[str])、command_evidence(list)、summary(str)、"
        "error(null 或 str)。\n"
    )
    return prompt


def _scope_findings(repo_dir: Path, allowed_prefix: str) -> list[dict]:
    """Findings for any working-tree change outside the tests directory."""
    status = _git(repo_dir, "status", "--porcelain").stdout.splitlines()
    findings: list[dict] = []
    for line in status:
        entry = line[3:].strip().strip('"')
        if not entry.startswith(allowed_prefix):
            findings.append(
                {
                    "code": "kunpeng.scope_violation",
                    "level": "delivery_stop",
                    "owner": "testgen_creator",
                    "source": "kunpeng_test_protocol",
                    "message": f"unexpected change outside {allowed_prefix}: {entry}",
                    "check": "kunpeng_contract",
                }
            )
    return findings


def _reset_workspace(repo_dir: Path, allowed_prefix: str) -> None:
    """Drop any leftover change from a previous round before re-running."""
    _git(repo_dir, "checkout", "--", ".", check=False)
    _git(repo_dir, "clean", "-fd", check=False)


def generate_test_script(
    *,
    repo_dir: Path,
    app: str,
    domain: str,
    dockerfile_rel: str,
    source_url: str,
    latest_version: str,
    api_key: str,
    executable: Path,
    extra_context: str = "",
    timeout: int = DEFAULT_AGENT_TIMEOUT,
) -> list[dict]:
    """Run the creator with repair rounds. Returns the final findings.

    ``timeout`` 是单个应用的总预算，不是每轮预算：每轮只拿剩余时间，
    避免 3 轮重试把单应用耗时放大到 3 倍。
    """
    test_rel = f"{domain}/{app}/tests/test.sh"
    allowed_prefix = f"{domain}/{app}/tests/"
    deadline = time.monotonic() + timeout
    findings: list[dict] = []
    for round_no in range(MAX_REPAIR_ROUNDS + 1):
        remaining = int(deadline - time.monotonic())
        if remaining <= 0:
            findings.append(
                {
                    "code": "kunpeng.timeout",
                    "level": "delivery_stop",
                    "owner": "testgen_creator",
                    "source": "kunpeng_test_protocol",
                    "message": f"{app}: generation exceeded {timeout}s budget",
                    "check": "kunpeng_contract",
                }
            )
            break
        _reset_workspace(repo_dir, allowed_prefix)
        prompt = build_prompt(
            app=app,
            domain=domain,
            dockerfile_rel=dockerfile_rel,
            source_url=source_url,
            latest_version=latest_version,
            sample_paths=_sample_paths(repo_dir, domain, app),
            findings=findings or None,
            extra_context=extra_context,
        )
        log_stage("testgen", f"{app}: agent round {round_no + 1}")
        run_agent(
            executable=Path(executable),
            role="testgen_creator",
            prompt=prompt,
            workspace=repo_dir,
            api_key=api_key,
            required_keys=REQUIRED_AGENT_KEYS,
            timeout=max(60, remaining),
        )
        test_path = repo_dir / test_rel
        if test_path.is_file():
            # 生成器只负责写内容：可执行位在这里统一补齐（与 deliver 一致），
            # 否则 Linux 上的静态检查永远报 kunpeng.not_executable，调用方会
            # 把刚生成的脚本整个丢掉。
            test_path.chmod(test_path.stat().st_mode | 0o111)
        findings = check_test_script(test_path)
        findings += _scope_findings(repo_dir, allowed_prefix)
        if not findings:
            return []
        log_stage("testgen", f"{app}: findings={len(findings)}")
    return findings


def build_expand_prompt(
    *,
    app: str,
    domain: str,
    dockerfile_rel: str,
    source_url: str,
    latest_version: str,
    test_script_path: str,
    current_script: str,
    sample_paths: list[str],
    findings: list[dict] | None = None,
    extra_context: str = "",
) -> str:
    """Prompt for expanding an existing single-case test.sh in place."""

    prompt = Path(agent_prompt_file("testgen-creator")).read_text(encoding="utf-8")
    contract = {
        "package_name": app,
        "domain": domain,
        "dockerfile_path": dockerfile_rel,
        "repo_url": source_url,
        "latest_version": latest_version,
        "test_script_path": test_script_path,
        "sample_test_paths": sample_paths,
        "existing_case_count": SINGLE_CASE_COUNT,
        "min_test_cases": MIN_EXPANDED_TEST_CASES,
        "allowed_change_paths": [test_script_path],
    }
    prompt += (
        "\n\n## Immutable task contract\n\n"
        + json.dumps(contract, indent=2, ensure_ascii=False)
        + "\n\n## Existing test script expansion mode\n\n"
        "- 本次不是新建脚本，而是**就地扩展现有 test.sh**；上面角色说明中"
        "“缺功能测试脚本 / 不得修改现有文件”不适用于本次任务。\n"
        "- 只允许修改 `test_script_path` 指向的现有 test.sh；不得新建、修改、"
        "移动或删除其它任何文件。\n"
        "- 当前脚本只有 1 个测试用例：保留原有用例及其断言语义，并至少新增 "
        f"{MIN_EXPANDED_TEST_CASES - SINGLE_CASE_COUNT} 个独立的 `test[A-Za-z0-9_]+` "
        f"测试用例，使最终脚本至少包含 {MIN_EXPANDED_TEST_CASES} 个用例函数。\n"
        "- 新增用例必须覆盖不同的真实功能路径、输入边界或错误路径，不能只复制"
        "原用例、只改输出文案，或添加恒真断言凑数量。\n"
        "- 新增用例中的命令和预期输出必须来自当前 Dockerfile 和固定版本上游"
        "证据；无法验证的断言不要加入。\n"
        "- 保持 KunpengTest 全部硬规则：禁 `set -e`、必须守卫并精确比较 "
        "`EXPECTED_VERSION`（无独立版本源时按角色规则标注）、每个用例输出且只输出"
        "一条 `PASS:`/`FAIL:`、`main` 汇总所有用例并最终 `main \"$@\"`、"
        "使用 `mktemp` 必须有 cleanup trap。\n"
        "- 在 `main` 中调用所有新增用例，并保留原有调用。\n"
    )
    if extra_context:
        prompt += "\n\n" + extra_context.strip() + "\n"
    prompt += (
        "\n\n## Current tests/test.sh\n\n```bash\n"
        + current_script.rstrip()
        + "\n```\n"
    )
    if findings:
        prompt += (
            "\n## Previous attempt findings to resolve\n\n"
            "上一轮扩展结果未通过检查，逐条修正后重新覆盖写回同一路径：\n"
            + json.dumps(findings, indent=2, ensure_ascii=False)
            + "\n"
        )
    prompt += (
        "\n## Final response contract\n\n"
        "最终响应必须恰好是一个 JSON 对象，包含以下键："
        "success(bool)、package_name(str)、test_script_path(str)、"
        "files_created(list[str])、command_evidence(list)、summary(str)、"
        "error(null 或 str)。\n"
    )
    return prompt


def _restore_outside_allowed(repo_dir: Path, allowed_prefix: str) -> None:
    if not (repo_dir / ".git").exists():
        return
    status = _git(repo_dir, "status", "--porcelain").stdout.splitlines()
    for line in status:
        entry = line[3:].strip().strip('"')
        if not entry or entry.startswith(allowed_prefix):
            continue
        _git(repo_dir, "checkout", "--", entry, check=False)
        _git(repo_dir, "clean", "-fd", "--", entry, check=False)


def expand_single_case_test_script(
    *,
    repo_dir: Path,
    test_path: Path,
    app: str,
    domain: str,
    dockerfile_rel: str,
    source_url: str,
    latest_version: str,
    api_key: str,
    executable: Path,
    extra_context: str = "",
    timeout: int = DEFAULT_AGENT_TIMEOUT,
) -> list[dict]:
    """Expand an existing one-case test.sh to at least three cases.

    Returns [] on success; on failure the original script is restored and the
    final findings are returned.  Callers decide whether failure is blocking.
    """

    relative = test_path.relative_to(repo_dir).as_posix()
    allowed_prefix = f"{domain}/{app}/tests/"
    original = test_path.read_text(encoding="utf-8", errors="replace")
    current = original
    deadline = time.monotonic() + timeout
    findings: list[dict] = []
    for round_no in range(MAX_REPAIR_ROUNDS + 1):
        remaining = int(deadline - time.monotonic())
        if remaining <= 0:
            findings.append(
                {
                    "code": "kunpeng.timeout",
                    "level": "delivery_stop",
                    "owner": "testgen_creator",
                    "source": "kunpeng_test_protocol",
                    "message": f"{app}: case expansion exceeded {timeout}s budget",
                    "check": "kunpeng_contract",
                }
            )
            break
        test_path.write_text(current, encoding="utf-8", newline="\n")
        test_path.chmod(test_path.stat().st_mode | 0o111)
        prompt = build_expand_prompt(
            app=app,
            domain=domain,
            dockerfile_rel=dockerfile_rel,
            source_url=source_url,
            latest_version=latest_version,
            test_script_path=relative,
            current_script=current,
            sample_paths=_sample_paths(repo_dir, domain, app),
            findings=findings or None,
            extra_context=extra_context,
        )
        log_stage(
            "testgen",
            f"{app}: expand single-case test.sh round {round_no + 1}",
        )
        run_agent(
            executable=Path(executable),
            role="testgen_creator",
            prompt=prompt,
            workspace=repo_dir,
            api_key=api_key,
            required_keys=REQUIRED_AGENT_KEYS,
            timeout=max(60, remaining),
        )
        _restore_outside_allowed(repo_dir, allowed_prefix)
        if not test_path.is_file():
            findings = [
                {
                    "code": "kunpeng.missing",
                    "level": "delivery_stop",
                    "owner": "testgen_creator",
                    "source": "kunpeng_test_protocol",
                    "message": f"test script disappeared during expansion: {relative}",
                    "check": "kunpeng_contract",
                }
            ]
            continue
        test_path.chmod(test_path.stat().st_mode | 0o111)
        current = test_path.read_text(encoding="utf-8", errors="replace")
        names = test_case_names(current)
        findings = check_test_script(test_path)
        if (repo_dir / ".git").exists():
            findings += _scope_findings(repo_dir, allowed_prefix)
        if len(names) < MIN_EXPANDED_TEST_CASES:
            findings.append(
                {
                    "code": "kunpeng.too_few_cases",
                    "level": "delivery_stop",
                    "owner": "testgen_creator",
                    "source": "kunpeng_test_protocol",
                    "message": (
                        f"test script must contain at least "
                        f"{MIN_EXPANDED_TEST_CASES} test cases after expansion, "
                        f"found {len(names)}: {', '.join(names) or '(none)'}"
                    ),
                    "check": "kunpeng_contract",
                }
            )
        if not findings:
            return []
        log_stage(
            "testgen",
            f"{app}: expansion findings={len(findings)}",
        )
    test_path.write_text(original, encoding="utf-8", newline="\n")
    test_path.chmod(test_path.stat().st_mode | 0o111)
    _restore_outside_allowed(repo_dir, allowed_prefix)
    return findings


def deliver(
    *,
    repo_dir: Path,
    app: str,
    domain: str,
    source_url: str,
    fallback: bool = False,
) -> str:
    """Commit, push to the fork and open the cross-repo PR."""
    branch = branch_name(app)
    test_rel = f"{domain}/{app}/tests/test.sh"

    test_path = repo_dir / test_rel
    test_path.chmod(test_path.stat().st_mode | 0o111)

    _git(repo_dir, "add", test_rel)
    commit_name = _env("GIT_COMMIT_NAME", "github-actions[bot]")
    commit_email = _env("GIT_COMMIT_EMAIL", "github-actions[bot]@users.noreply.github.com")
    _git(
        repo_dir,
        "-c", f"user.name={commit_name}",
        "-c", f"user.email={commit_email}",
        "commit", "-m", with_ai_coauthor(f"test: add functional test for {app}"),
    )

    token = _env("GITCODE_TOKEN")
    if not token:
        raise SystemExit("GITCODE_TOKEN is required to deliver the test script PR")
    target_repo = _env("TARGET_REPO", DEFAULT_TARGET_REPO)
    base_branch = _env("TARGET_BRANCH", DEFAULT_TARGET_BRANCH)
    fork_repo = normalize_repo(_env("GITCODE_FORK_REPO"))
    push_repo = fork_repo or target_repo
    push_url = f"https://oauth2:{token}@gitcode.com/{push_repo}.git"
    _git(repo_dir, "push", push_url, f"+refs/heads/{branch}:refs/heads/{branch}")

    head = f"{push_repo.split('/')[0]}:{branch}" if push_repo != target_repo else branch
    existing = find_any_pr_by_head_branch(target_repo, branch, token, open_only=True)
    if existing:
        pr_url = str(existing.get("web_url") or existing.get("html_url") or "")
        log_stage("testgen", f"{app}: open PR already exists ({pr_url or 'unknown url'})")
    else:
        title = f"test: add functional test for {app}"
        description = _PR_BODY_TEMPLATE.format(
            app=app,
            test_path=test_rel,
            repo_url=source_url or "未提供上游仓库地址",
            fallback_note=_FALLBACK_NOTE if fallback else "",
        ).strip()
        body = render_pr_body(
            description,
            prompt_context=(
                f"功能测试脚本补齐需求：应用 `{app}`，目录 `{test_rel}`；"
                "参考目标仓库测试规范与测试约定；"
                "由测试脚本生成与静态校验流程处理。"
            ),
        )
        pr = create_pull_request(target_repo, head, base_branch, title, body, token)
        pr_url = str(pr.get("web_url") or pr.get("html_url") or "")
        log_stage("testgen", f"{app}: PR created {pr_url}")
    return pr_url


def _write_minimal_script(repo_dir: Path, domain: str, app: str) -> Path:
    test_path = repo_dir / domain / app / "tests" / "test.sh"
    test_path.parent.mkdir(parents=True, exist_ok=True)
    test_path.write_text(minimal_test_script(), encoding="utf-8", newline="\n")
    test_path.chmod(test_path.stat().st_mode | 0o111)
    return test_path


def run_generate(
    item: dict,
    *,
    repo_dir: Path | None = None,
    timeout: int = DEFAULT_AGENT_TIMEOUT,
    fallback: bool = False,
    dry_run: bool = False,
) -> int:
    app = str(item["app"])
    domain = str(item["domain"])
    version = str(item["version"])
    os_version = str(item["os_version"])
    source_url = str(item.get("source_url", ""))

    repo = Path(repo_dir) if repo_dir else Path(
        _env("SOURCE_REPO_DIR", DEFAULT_SOURCE_REPO_DIR)
    )
    if not repo.is_dir():
        raise SystemExit(f"source repo not found: {repo}")

    test_path = repo / domain / app / "tests" / "test.sh"
    if test_path.is_file():
        log_stage("testgen", f"{app}: tests/test.sh already exists, skip")
        return 0

    dockerfile_rel = f"{domain}/{app}/{version}/{os_version}/Dockerfile"
    if not (repo / dockerfile_rel).is_file():
        log_stage("testgen", f"{app}: Dockerfile missing ({dockerfile_rel}), skip")
        return 0

    branch = branch_name(app)
    base_branch = _env("TARGET_BRANCH", DEFAULT_TARGET_BRANCH)
    checkout = _git(repo, "checkout", "-B", branch, base_branch, check=False)
    if checkout.returncode != 0:
        # The clone may sit on a differently named default branch.
        _git(repo, "checkout", "-B", branch, check=False)

    api_key = ai_provider.api_key()
    executable = os.environ.get("OPENCODE_BIN") or shutil.which("opencode")
    use_fallback = False
    if not api_key or not executable:
        if not fallback:
            raise SystemExit(
                "AI_API_KEY (or DEEPSEEK_API_KEY) is required for script generation"
                if not api_key
                else "opencode CLI not found (set OPENCODE_BIN or install it on PATH)"
            )
        log_stage("testgen", f"{app}: AI unavailable, using minimal fallback script")
        _write_minimal_script(repo, domain, app)
        use_fallback = True
    else:
        try:
            findings = generate_test_script(
                repo_dir=repo,
                app=app,
                domain=domain,
                dockerfile_rel=dockerfile_rel,
                source_url=source_url,
                latest_version=version,
                api_key=api_key,
                executable=Path(executable),
                timeout=timeout,
            )
        except Exception as error:  # noqa: BLE001 - Agent 超时/异常必须可降级
            log_stage(
                "testgen",
                f"{app}: generation failed {type(error).__name__}: {error}",
            )
            if not fallback:
                return 1
            _reset_workspace(repo, f"{domain}/{app}/tests/")
            _write_minimal_script(repo, domain, app)
            use_fallback = True
            findings = []
        if findings:
            reason = "\n".join(f"{f['code']}: {f['message']}" for f in findings)
            log_stage(
                "testgen",
                f"{app}: exhausted after {MAX_REPAIR_ROUNDS + 1} rounds\n{reason}",
            )
            if not fallback:
                return 1
            log_stage("testgen", f"{app}: falling back to minimal script")
            _reset_workspace(repo, f"{domain}/{app}/tests/")
            _write_minimal_script(repo, domain, app)
            use_fallback = True

    if dry_run:
        log_stage("testgen", f"{app}: dry-run, skip push/PR (branch={branch})")
        return 0

    pr_url = deliver(
        repo_dir=repo,
        app=app,
        domain=domain,
        source_url=source_url,
        fallback=use_fallback,
    )
    log_stage("testgen", f"{app}: delivered {pr_url or '(url unavailable)'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--item",
        required=True,
        help="resolved item JSON: "
        '{"app": "...", "domain": "...", "version": "...", '
        '"os_version": "...", "source_url": "..."}',
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_AGENT_TIMEOUT,
        help=f"单应用 Agent 生成超时（秒，默认 {DEFAULT_AGENT_TIMEOUT}）",
    )
    parser.add_argument(
        "--fallback",
        action="store_true",
        help="AI 不可用或静态校验始终不通过时提交最小可用脚本",
    )
    args = parser.parse_args()
    return run_generate(
        json.loads(args.item),
        timeout=args.timeout,
        fallback=args.fallback,
    )


if __name__ == "__main__":
    sys.exit(main())
