"""conda-ecopkgs ``packages/<pkg>/tests/cases.yml`` 静态契约。

目标仓的 CI（``scripts/update.py`` + ``scripts/test-runner.py``）会用
``subprocess.run(cmd, shell=True)`` 在已激活的 conda 环境里逐条执行用例，
注入 ``PKG_VERSION`` / ``OS_VERSION`` / ``ARCH``；任意 ``fail``/``error``
都会让 PR 变红。这里只做静态校验，真正的可用性由目标仓 CI 兜底。
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

# 首行标记：带该标记的 cases.yml 视为流水线自动生成，允许被重新生成覆盖。
GENERATED_MARKER = "# generated-by: auto-upgrade"
# 通用模板里的两条基线用例，只有它们时说明还没有包级功能测试。
BASELINE_CASE_NAMES = frozenset({"installed-version", "package-integrity"})

_ALLOWED_CATEGORIES = frozenset({"functional", "smoke", "integration"})
_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_VERSION_REF_RE = re.compile(r"\$\{?PKG_VERSION")
# 生成期不允许联网、提权或改动环境；这些命令在验证容器里要么失败要么不可复现。
_FORBIDDEN_RE = re.compile(
    r"(?:^|[\s;|&])(?:sudo|curl|wget|git\s+clone|conda\s+(?:install|create)"
    r"|pip3?\s+install|dnf|yum|apt(?:-get)?)\b"
)
# 只证明"文件在 / 命令存在 / 打印帮助"的用例不算真实行为断言。
_NON_BEHAVIOR_RE = re.compile(
    r"^\s*(?:ls|test\s+-[ef]|command\s+-v|which)\b|--help\s*$|--version\s*$"
)

_MIN_TIMEOUT = 30
_MAX_TIMEOUT = 300
_MAX_CMD_LENGTH = 2000


def _finding(code: str, message: str) -> dict[str, str]:
    return {
        "code": code,
        "level": "testgen_fallback",
        "owner": "conda_testgen_creator",
        "source": "conda_ecopkgs_cases",
        "message": message,
    }


def is_auto_generated(text: str) -> bool:
    """首行（忽略空行）是自动生成标记时返回 True。"""
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        return stripped == GENERATED_MARKER
    return False


def parsed_cases(text: str) -> list[dict]:
    """解析 ``cases`` 列表；格式不合法时返回空列表。"""
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return []
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list):
        return []
    return [item for item in cases if isinstance(item, dict)]


def is_baseline_only(text: str) -> bool:
    """只包含通用模板的两条基线用例时返回 True。"""
    names = {str(item.get("name") or "") for item in parsed_cases(text)}
    return bool(names) and names == set(BASELINE_CASE_NAMES)


def check_cases(text: str) -> list[dict[str, str]]:
    """校验 cases.yml 文本，返回可读问题列表（空表示通过）。"""
    findings: list[dict[str, str]] = []
    stripped = (text or "").strip()
    if not stripped:
        return [_finding("conda.cases_empty", "cases.yml 为空")]
    if not is_auto_generated(stripped):
        findings.append(
            _finding(
                "conda.cases_marker",
                f"首行必须是自动生成标记 {GENERATED_MARKER!r}，"
                "否则流水线无法判断该文件是否可安全改写",
            )
        )
    try:
        data = yaml.safe_load(stripped)
    except yaml.YAMLError as error:
        return findings + [
            _finding("conda.cases_yaml", f"YAML 无法解析：{error}")
        ]
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        return findings + [
            _finding("conda.cases_list", "顶层必须有非空的 cases 列表")
        ]

    names: set[str] = set()
    has_version_ref = False
    has_behavior = False
    for index, case in enumerate(cases, 1):
        where = f"cases[{index}]"
        if not isinstance(case, dict):
            findings.append(_finding("conda.case_object", f"{where} 必须是映射"))
            continue
        name = str(case.get("name") or "").strip()
        if not _NAME_RE.fullmatch(name):
            findings.append(
                _finding(
                    "conda.case_name",
                    f"{where}.name 必须是 ^[a-z][a-z0-9-]*$，当前为 {name!r}",
                )
            )
        elif name in names:
            findings.append(
                _finding("conda.case_duplicate", f"用例名重复：{name}")
            )
        names.add(name)

        if not str(case.get("description") or "").strip():
            findings.append(
                _finding("conda.case_description", f"{where} 缺少 description")
            )
        category = str(case.get("category") or "functional")
        if category not in _ALLOWED_CATEGORIES:
            findings.append(
                _finding(
                    "conda.case_category",
                    f"{where}.category 必须是 {sorted(_ALLOWED_CATEGORIES)} 之一",
                )
            )

        cmd = case.get("cmd")
        if not isinstance(cmd, str) or not cmd.strip():
            findings.append(_finding("conda.case_cmd", f"{where} 缺少 cmd"))
            continue
        if "\n" in cmd or "\r" in cmd:
            findings.append(
                _finding("conda.case_multiline", f"{where}.cmd 必须是单行命令")
            )
        if len(cmd) > _MAX_CMD_LENGTH:
            findings.append(
                _finding("conda.case_cmd_length", f"{where}.cmd 超过 {_MAX_CMD_LENGTH} 字符")
            )
        if _FORBIDDEN_RE.search(cmd):
            findings.append(
                _finding(
                    "conda.case_forbidden",
                    f"{where}.cmd 含联网/提权/改环境命令，验证容器内不可用",
                )
            )
        if _VERSION_REF_RE.search(cmd):
            has_version_ref = True
        if not _NON_BEHAVIOR_RE.search(cmd):
            has_behavior = True

        timeout = case.get("timeout", 120)
        if not isinstance(timeout, int) or not _MIN_TIMEOUT <= timeout <= _MAX_TIMEOUT:
            findings.append(
                _finding(
                    "conda.case_timeout",
                    f"{where}.timeout 必须是 {_MIN_TIMEOUT}-{_MAX_TIMEOUT} 之间的整数",
                )
            )

    if not has_version_ref:
        findings.append(
            _finding(
                "conda.cases_version_ref",
                "至少一条用例的 cmd 必须引用 ${PKG_VERSION}，"
                "禁止硬编码版本号或从 OS_VERSION/ARCH 反推",
            )
        )
    if not has_behavior:
        findings.append(
            _finding(
                "conda.cases_no_behavior",
                "至少一条用例必须执行真实功能（import/子命令/数据往返），"
                "不能只有 ls、command -v 或 --help",
            )
        )
    return findings


def check_cases_file(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return [_finding("conda.cases_missing", f"{path} 不存在")]
    return check_cases(path.read_text(encoding="utf-8", errors="replace"))
