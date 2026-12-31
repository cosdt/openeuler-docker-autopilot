"""KunpengTest functional-test script contract (scenario four).

Validates a generated ``test.sh`` against the KunpengTest rules documented at
https://github.com/opensourceways/upstream-dashboard/blob/KunpengTest/README.md
(the CI there runs the script via ``docker run --entrypoint bash`` with the
script directory mounted read-only at /tmp/eptest and five injected
environment variables).  All checks are static; the workflow never builds or
runs the image in scenario four.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

_LINT_TIMEOUT_SECONDS = 30

_REQUIRED_SHEBANG = "#!/bin/bash"

# `set -e` (and its -o errexit spelling) aborts the script on the first
# failed assertion, which distorts per-case PASS/FAIL output and the exit
# code.  KunpengTest 4.7 forbids it.  The option block is captured first
# and inspected separately so `set -o pipefail` (allowed) never matches.
_SET_OPTIONS_RE = re.compile(r"^\s*set\s+(-[A-Za-z]+)\b", re.MULTILINE)
_SET_ERREXIT_RE = re.compile(r"^\s*set\s+-o\s+errexit\b", re.MULTILINE)

# Function definitions: any name starting with `test` is parsed by the CI as a
# test case and must match test[A-Za-z0-9_]+ (KunpengTest 4.7).
_FUNC_DEF_RE = re.compile(
    r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_-]*)\s*\(\)",
    re.MULTILINE,
)
_VALID_TEST_FUNC_RE = re.compile(r"^test[A-Za-z0-9_]+$")

# Prompt-facing summary of the rules enforced by check_test_script.  Every
# generator/replay prompt that can write tests/test.sh should include it so the
# agent knows the static contract before producing a candidate.
KUNPENG_TEST_CONTRACT_RULES = """\
KunpengTest `tests/test.sh` static contract (both upstream CI and the native
`runtime_test` harness run it in a fresh container via
`docker run --entrypoint bash <image> test.sh`, so the image ENTRYPOINT is
bypassed; every rule below is checked before delivery):
- The first line must be exactly `#!/bin/bash`; the script must pass `bash -n`
  and have the executable bit set.
- NEVER use `set -e`, `set -euo pipefail`, or `set -o errexit`: a failed
  assertion must not abort the remaining cases. `set -uo pipefail` is allowed.
- Guard `EXPECTED_VERSION` as required (for example
  `: "${EXPECTED_VERSION:?EXPECTED_VERSION is required}"`) and compare it
  exactly with real software output or package metadata. If the application has
  no independent version source, add `# KunpengTest: version-evidence=upstream`
  after the shebang and keep real functional assertions. Never derive or
  compare the version from `DOCKER_TAG`.
- Use at least one test case named `test[A-Za-z0-9_]+`; each case prints a
  `PASS: ...` line on success and a `FAIL: ...` line on failure, and returns via
  plain `return`. Manual `exit 0` is forbidden; end with `main "$@"` and let its
  return status decide the exit code.
- If the script uses `mktemp`, it MUST install a `trap ... EXIT` that removes the
  temporary files; background processes must also be stopped in the trap.
- Never call Docker commands inside `test.sh` (the script already runs inside
  the image under test), and do not download network content.
- Service tests must start the application themselves in the background using
  the image entrypoint or server command from the Dockerfile, wait for
  readiness with a bounded loop, and stop it in the cleanup trap; then exercise
  a real protocol or data path.
"""

# A manual `exit 0` bypasses the failure tally (convention A) or shUnit2's
# exit-code takeover (convention B).  The prompt requires plain `return`.
_EXIT_ZERO_RE = re.compile(r"^\s*exit\s+0\b", re.MULTILINE)

# The script must fail fast when the CI forgot EXPECTED_VERSION.
_VERSION_GUARD_RES = (
    re.compile(r"EXPECTED_VERSION:\?"),
    re.compile(r"-\s*z\s+\"?\$\{?EXPECTED_VERSION\b"),
    re.compile(r"-\s*n\s+\"?\$\{?EXPECTED_VERSION\b"),
)
_EXPECTED_VERSION_RE = re.compile(r"\bEXPECTED_VERSION\b")

# Convention A output: one PASS:/FAIL: line per case.
_PASS_LINE_RE = re.compile(r"\bPASS:\s")
_FAIL_LINE_RE = re.compile(r"\bFAIL:\s")

# The script runs *inside* the image under test; container lifecycle
# operations are forbidden (and pointless) there.
_DOCKER_RE = re.compile(
    r"\bdocker\s+(?:build|run|exec|stop|rm|pull|logs|start|restart|kill|create|ps)\b"
)

_MKTEMP_RE = re.compile(r"\bmktemp\b")
_TRAP_RE = re.compile(r"\btrap\b")

# 一个用例必须能失败：至少出现比较、grep/diff、case 或命令退出码判断。
# 只有 echo "PASS: ..." 的"测试"什么也证明不了，必须拦下。
_ASSERTION_RE = re.compile(
    r"(?m)(?:\[\[?[^\n]*\]\]?"
    r"|\btest\s+-?[A-Za-z0-9_$]"
    r"|\b(?:grep|egrep|fgrep|diff|cmp)\b"
    r"|\bcase\s+[^\n]+\s+in\b"
    r"|\bif\s+"
    r"|\|\|)"
)
# 只把 EXPECTED_VERSION 当必填守卫不算断言；它必须真的和软件输出比较。
_VERSION_GUARD_SUB_RE = re.compile(r"\$\{EXPECTED_VERSION:[^}]*\}")
_VERSION_COMPARISON_RE = re.compile(
    r"(?:==|!=|=~|-eq|-ne|-lt|-gt|-le|-ge|\bgrep\b|\bcase\b"
    r"|\[\[?[^\n]*\]\]?|\btest\s)"
)
# EXPECTED_VERSION 常见写法是先赋给局部变量再比较：
#   local expected="${EXPECTED_VERSION:?...}"
#   if [ "${actual}" = "${expected}" ]; then
_VERSION_ALIAS_RE = re.compile(
    r"(?m)^\s*(?:local\s+|declare\s+|readonly\s+|export\s+)?"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)="
    r"\"?\$\{?EXPECTED_VERSION\b"
)
# 无独立版本证据的应用可显式声明由流水线根据上游 tag / commit / 制品证据核对版本。
# 该标记只豁免“必须有精确版本断言”，不允许借它用 DOCKER_TAG 等自我声明伪造版本检查。
_UPSTREAM_VERSION_EVIDENCE_RE = re.compile(
    r"^#\s*KunpengTest:\s*version-evidence=upstream\s*$",
    re.MULTILINE,
)
# 可接受的「真实版本来源」：软件自身输出或发行包元数据。
# CI 注入的 DOCKER_TAG 是镜像 tag，不是软件输出，不能拿来和 EXPECTED_VERSION 自证。
_SOFTWARE_VERSION_SOURCE_RES = (
    re.compile(r"importlib\.metadata", re.IGNORECASE),
    re.compile(r"\bfrom\s+importlib\s+import\s+metadata\b", re.IGNORECASE),
    re.compile(r"\bpip3?\s+(?:show|freeze|list)\b", re.IGNORECASE),
    re.compile(r"\b(?:dpkg-query|rpm)\s+-[A-Za-z]*q", re.IGNORECASE),
    re.compile(r"__version__"),
    re.compile(r"--version\b"),
    re.compile(r"\s-(?:v|V|version)\b"),
)
# 由 DOCKER_TAG 派生出的变量，例如 `tag_version="${DOCKER_TAG%%-*}"`。
_CI_TAG_ALIAS_RE = re.compile(
    r"(?m)^\s*(?:local\s+|declare\s+|readonly\s+|export\s+)?"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)="
    r"[^\n]*\bDOCKER_TAG\b"
)


class KunpengContractError(ValueError):
    """Raised when a generated test script violates the KunpengTest rules."""

    def __init__(
        self,
        message: str,
        *,
        findings: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.findings = list(findings or ())


def _finding(code: str, message: str) -> dict[str, str]:
    return {
        "code": code,
        "level": "delivery_stop",
        "owner": "testgen_creator",
        "source": "kunpeng_test_protocol",
        "message": message,
        "check": "kunpeng_contract",
    }


_BASH_LINTER: str | None = None
_BASH_LINTER_CHECKED = False


def _bash_linter() -> str | None:
    """返回可用的 bash；WSL 等"存在但跑不动"的 bash 直接视为不可用。"""
    global _BASH_LINTER, _BASH_LINTER_CHECKED
    if _BASH_LINTER_CHECKED:
        return _BASH_LINTER
    _BASH_LINTER_CHECKED = True
    bash = shutil.which("bash")
    if bash is None:
        return None
    try:
        probe = subprocess.run(
            [bash, "-n", "-s"],
            input="if [ 1 = 1 ]; then :; fi\n",
            capture_output=True,
            text=True,
            timeout=_LINT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if probe.returncode != 0:
        return None
    _BASH_LINTER = bash
    return bash


def _lint_syntax(path: Path) -> str | None:
    """Return Bash's complaint about the script, or None when it parses."""
    bash = _bash_linter()
    if bash is None:
        return None
    try:
        # 走 stdin 而不是文件路径：Windows 上的 WSL bash 读不到 D:\... 路径，
        # 会误报 exit code 127。
        completed = subprocess.run(
            [bash, "-n", "-s"],
            input=path.read_text(encoding="utf-8", errors="replace"),
            capture_output=True,
            text=True,
            timeout=_LINT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode == 0:
        return None
    if completed.returncode == 127:
        # `bash` was found but could not be started (e.g. a WSL shim on
        # Windows); that says nothing about the script's syntax.
        return None
    detail = " ".join((completed.stderr or completed.stdout or "").split())
    return detail[:300] or f"exit code {completed.returncode}"


# A here-document may embed C/C++/Go/Python source whose closing `}` sits at
# column 0.  That brace closes the embedded program, not the shell function, so
# function extraction must ignore heredoc bodies.
_HEREDOC_START_RE = re.compile(
    r"(?<!<)<<-?\s*(?:(?P<quote>['\"])(?P<quoted>[^'\"]+)(?P=quote)"
    r"|(?P<bare>[A-Za-z_][A-Za-z0-9_]*))"
)


def _shell_function_lines(text: str):
    """Yield shell lines outside here-document bodies."""

    terminator: str | None = None
    for line in text.splitlines():
        if terminator is not None:
            if line.strip() == terminator:
                terminator = None
            continue
        yield line
        match = _HEREDOC_START_RE.search(line)
        if match:
            terminator = match.group("quoted") or match.group("bare")


def _case_bodies(text: str) -> dict[str, str]:
    """Return each top-level ``test*`` shell function body.

    Only shell lines outside here-documents are parsed; otherwise a closing
    brace inside an embedded program would truncate the body before the shell
    assertions.  Inline one-line cases are supported as well.
    """

    bodies: dict[str, str] = {}
    current_name: str | None = None
    current_is_test = False
    current_lines: list[str] = []
    for line in _shell_function_lines(text):
        if current_name is not None:
            if re.match(r"^\}", line):
                if current_is_test:
                    bodies[current_name] = "\n".join(current_lines)
                current_name = None
                current_is_test = False
                current_lines = []
            elif current_is_test:
                current_lines.append(line)
            continue
        match = _FUNC_DEF_RE.match(line)
        if not match:
            continue
        name = match.group(1)
        is_test = bool(_VALID_TEST_FUNC_RE.match(name))
        tail = line[match.end():]
        opening = tail.find("{")
        if opening != -1:
            after = tail[opening + 1:]
            closing = after.find("}")
            if closing != -1:
                if is_test:
                    bodies[name] = after[:closing]
                continue
        current_name = name
        current_is_test = is_test
        current_lines = []
    return bodies


def _asserts_expected_version(text: str) -> bool:
    """EXPECTED_VERSION 是否参与比较（支持先赋给局部变量再比较）。"""
    lines = text.splitlines()
    for line in lines:
        if "EXPECTED_VERSION" not in line:
            continue
        stripped = _VERSION_GUARD_SUB_RE.sub("", line)
        if "EXPECTED_VERSION" not in stripped:
            continue
        if _VERSION_COMPARISON_RE.search(stripped):
            return True
    for match in _VERSION_ALIAS_RE.finditer(text):
        alias = re.compile(rf"\$\{{?{re.escape(match.group('name'))}\b")
        for line in lines:
            if "EXPECTED_VERSION" in line:
                continue
            if alias.search(line) and _VERSION_COMPARISON_RE.search(line):
                return True
    return False


def _has_software_version_source(text: str) -> bool:
    """脚本是否从软件输出或发行包元数据读取真实版本。"""
    return any(pattern.search(text) for pattern in _SOFTWARE_VERSION_SOURCE_RES)


def _compares_ci_tag_version(text: str) -> bool:
    """是否把 DOCKER_TAG 派生的版本与 EXPECTED_VERSION 做比较。"""
    expected_aliases = [
        match.group("name") for match in _VERSION_ALIAS_RE.finditer(text)
    ]
    tag_aliases = [
        match.group("name") for match in _CI_TAG_ALIAS_RE.finditer(text)
    ]
    expected_ref = re.compile(r"\$\{?EXPECTED_VERSION\b")
    expected_alias_refs = [
        re.compile(rf"\$\{{?{re.escape(name)}\b") for name in expected_aliases
    ]
    tag_refs = [
        re.compile(rf"\$\{{?{re.escape(name)}\b")
        for name in tag_aliases + ["DOCKER_TAG"]
    ]
    for line in text.splitlines():
        if _VERSION_COMPARISON_RE.search(line) is None:
            continue
        has_expected = expected_ref.search(line) is not None or any(
            pattern.search(line) for pattern in expected_alias_refs
        )
        if has_expected and any(pattern.search(line) for pattern in tag_refs):
            return True
    return False


def test_case_names(text: str) -> list[str]:
    """Return the valid KunpengTest ``test*`` case function names in a script."""

    names: list[str] = []
    for line in _shell_function_lines(text):
        match = _FUNC_DEF_RE.match(line)
        if match is None:
            continue
        name = match.group(1)
        if _VALID_TEST_FUNC_RE.match(name):
            names.append(name)
    return names


def check_test_script(path: Path) -> list[dict[str, str]]:
    """Return delivery-stop findings for a KunpengTest ``test.sh``.

    An empty list means the script satisfies every statically checkable
    KunpengTest rule.
    """
    path = Path(path)
    findings: list[dict[str, str]] = []

    if not path.is_file():
        findings.append(_finding("kunpeng.missing", f"test script not found: {path}"))
        return findings
    if path.stat().st_size == 0:
        findings.append(_finding("kunpeng.empty", f"test script is empty: {path}"))
        return findings

    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    first_line = lines[0].strip() if lines else ""
    if first_line != _REQUIRED_SHEBANG:
        findings.append(
            _finding(
                "kunpeng.shebang",
                f"first line must be exactly {_REQUIRED_SHEBANG}, got: {first_line!r}",
            )
        )

    syntax_detail = _lint_syntax(path)
    if syntax_detail:
        findings.append(
            _finding("kunpeng.shell_syntax", f"not valid Bash: {syntax_detail}")
        )

    set_e_used = _SET_ERREXIT_RE.search(text) is not None
    for match in _SET_OPTIONS_RE.finditer(text):
        if "e" in match.group(1)[1:]:
            set_e_used = True
    if set_e_used:
        findings.append(
            _finding(
                "kunpeng.set_e",
                "set -e / set -o errexit is forbidden: it aborts on the first "
                "failed assertion and distorts PASS/FAIL output and the exit "
                "code",
            )
        )

    case_names = test_case_names(text)
    for line in _shell_function_lines(text):
        match = _FUNC_DEF_RE.match(line)
        if match is None:
            continue
        name = match.group(1)
        if not name.startswith("test"):
            continue
        if not _VALID_TEST_FUNC_RE.match(name):
            findings.append(
                _finding(
                    "kunpeng.test_func_name",
                    f"function {name}() starts with 'test' but the CI only "
                    "recognises test[A-Za-z0-9_]+ names",
                )
            )
    if not case_names:
        findings.append(
            _finding(
                "kunpeng.no_test_case",
                "no test case function found: at least one "
                "test[A-Za-z0-9_]+ function is required so the report has "
                "test_cases",
            )
        )

    if not _EXPECTED_VERSION_RE.search(text):
        findings.append(
            _finding(
                "kunpeng.expected_version_missing",
                "EXPECTED_VERSION is never referenced: the CI injects it and "
                "the script must guard it as required",
            )
        )
    elif not any(guard.search(text) for guard in _VERSION_GUARD_RES):
        findings.append(
            _finding(
                "kunpeng.expected_version_guard",
                "EXPECTED_VERSION must be guarded as required, e.g. "
                "\": ${EXPECTED_VERSION:?EXPECTED_VERSION is required}\" "
                "or a -z/-n check",
            )
        )
    if _EXPECTED_VERSION_RE.search(text):
        if not _asserts_expected_version(text):
            if not _UPSTREAM_VERSION_EVIDENCE_RE.search(text):
                findings.append(
                    _finding(
                        "kunpeng.expected_version_not_asserted",
                        "EXPECTED_VERSION is only guarded, never compared with "
                        "the actual software output: assert the exact version, "
                        "e.g. [ \"${out}\" = \"${EXPECTED_VERSION}\" ], or read "
                        "package metadata (importlib.metadata / pip show / rpm "
                        "-q). If the application has no independent version "
                        "source, add '# KunpengTest: version-evidence=upstream' "
                        "and keep real functional assertions instead",
                    )
                )
        elif (
            _compares_ci_tag_version(text)
            and not _has_software_version_source(text)
        ):
            findings.append(
                _finding(
                    "kunpeng.expected_version_from_ci_tag",
                    "EXPECTED_VERSION is compared with a value derived from the "
                    "CI-injected DOCKER_TAG, which is not software output: use "
                    "the real version (--version, importlib.metadata.version, "
                    "pip show, rpm/dpkg query) instead",
                )
            )

    for name, body in _case_bodies(text).items():
        if not _ASSERTION_RE.search(body):
            findings.append(
                _finding(
                    "kunpeng.no_assertion",
                    f"{name}: no assertion that can fail (comparison, "
                    "grep/diff, case or command exit status); a case that "
                    "only echoes PASS does not prove functionality",
                )
            )

    if not _PASS_LINE_RE.search(text):
        findings.append(
            _finding(
                "kunpeng.pass_output_missing",
                "no 'PASS: ' line found: every test_xxx must output exactly "
                "one PASS: line on success (convention A)",
            )
        )
    if not _FAIL_LINE_RE.search(text):
        findings.append(
            _finding(
                "kunpeng.fail_output_missing",
                "no 'FAIL: ' line found: every test_xxx must output exactly "
                "one FAIL: line on failure (convention A)",
            )
        )

    if _EXIT_ZERO_RE.search(text):
        findings.append(
            _finding(
                "kunpeng.manual_exit_zero",
                "manual 'exit 0' is forbidden: use plain return from "
                "main/cases and let the last command decide the exit code",
            )
        )

    if _DOCKER_RE.search(text):
        findings.append(
            _finding(
                "kunpeng.docker_operations",
                "docker container lifecycle commands are forbidden inside "
                "test.sh (the script already runs inside the image under "
                "test)",
            )
        )

    if _MKTEMP_RE.search(text) and not _TRAP_RE.search(text):
        findings.append(
            _finding(
                "kunpeng.mktemp_without_trap",
                "mktemp is used without a trap cleanup: clean up temporary "
                "files on exit",
            )
        )

    # The executable bit does not exist on Windows filesystems, so the check
    # is Linux-only (the workflow always runs on Linux).
    if os.name != "nt" and not path.stat().st_mode & 0o111:
        findings.append(
            _finding(
                "kunpeng.not_executable",
                f"{path.name} must have the executable bit set",
            )
        )

    return findings
