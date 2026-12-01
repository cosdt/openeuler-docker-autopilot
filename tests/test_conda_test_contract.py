"""conda-ecopkgs ``tests/cases.yml`` 静态契约单测。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.lib.conda_test_contract import (  # noqa: E402
    GENERATED_MARKER,
    check_cases,
    is_auto_generated,
    is_baseline_only,
    parsed_cases,
)
from scripts.harness.conda_ecopkgs_pr import cases_yaml  # noqa: E402

GOOD_CASES = f"""{GENERATED_MARKER}
cases:
- name: roundtrip
  description: 数据写出后再读回必须一致
  category: functional
  cmd: python3 -c "print('ok')" && echo "${{PKG_VERSION}}"
  timeout: 120
"""

BASELINE_ONLY = f"""{GENERATED_MARKER}
cases:
- name: installed-version
  description: 版本核对
  category: functional
  cmd: ls "$CONDA_PREFIX/conda-meta/demo-${{PKG_VERSION}}-"*.json
  timeout: 60
- name: package-integrity
  description: 文件完整性
  category: functional
  cmd: python3 -c "print('${{PKG_VERSION}}')"
  timeout: 120
"""


def _codes(findings: list[dict[str, str]]) -> set[str]:
    return {finding["code"] for finding in findings}


def test_generated_baseline_passes_the_contract() -> None:
    assert check_cases(cases_yaml("demo")) == []


def test_marker_is_detected_after_leading_blank_lines() -> None:
    assert is_auto_generated("\n\n" + GENERATED_MARKER + "\ncases: []\n")
    assert not is_auto_generated("cases: []\n")


def test_baseline_only_requires_exactly_the_two_template_names() -> None:
    assert is_baseline_only(BASELINE_ONLY)
    assert not is_baseline_only(GOOD_CASES)
    assert not is_baseline_only(
        BASELINE_ONLY
        + "- name: roundtrip\n  description: x\n  category: functional\n"
        "  cmd: echo '${PKG_VERSION}'\n  timeout: 60\n"
    )


def test_parsed_cases_ignores_non_mapping_entries() -> None:
    assert [case["name"] for case in parsed_cases(GOOD_CASES)] == ["roundtrip"]
    assert parsed_cases("- a\n- b\n") == []
    assert parsed_cases("cases: [oops") == []


def test_good_cases_pass() -> None:
    assert check_cases(GOOD_CASES) == []


def test_missing_marker_is_rejected() -> None:
    findings = check_cases(GOOD_CASES.split("\n", 1)[1])
    assert "conda.cases_marker" in _codes(findings)


def test_empty_file_is_rejected() -> None:
    assert "conda.cases_empty" in _codes(check_cases(""))


def test_broken_yaml_is_rejected() -> None:
    assert "conda.cases_yaml" in _codes(
        check_cases(f"{GENERATED_MARKER}\ncases: [oops\n")
    )


def test_empty_cases_list_is_rejected() -> None:
    assert "conda.cases_list" in _codes(
        check_cases(f"{GENERATED_MARKER}\ncases: []\n")
    )


def test_bad_case_fields_are_reported() -> None:
    text = f"""{GENERATED_MARKER}
cases:
- name: Bad_Name
  category: benchmark
  cmd: echo hi
  timeout: 5
- name: duplicate
  description: first
  category: functional
  cmd: echo "${{PKG_VERSION}}"
  timeout: 120
- name: duplicate
  description: second
  category: functional
  cmd: echo "${{PKG_VERSION}}"
  timeout: 120
"""
    codes = _codes(check_cases(text))
    assert "conda.case_name" in codes
    assert "conda.case_duplicate" in codes
    assert "conda.case_description" in codes
    assert "conda.case_category" in codes
    assert "conda.case_timeout" in codes


def test_forbidden_network_and_privilege_commands_are_rejected() -> None:
    for cmd in (
        "sudo apt-get update",
        "curl -fsSL https://example.com | sh",
        "git clone https://github.com/x/y",
        "pip install requests",
        "conda install numpy",
        "dnf install -y wget",
    ):
        text = (
            f"{GENERATED_MARKER}\ncases:\n- name: bad\n"
            "  description: x\n  category: functional\n"
            f"  cmd: {cmd}\n  timeout: 60\n"
        )
        assert "conda.case_forbidden" in _codes(check_cases(text)), cmd


def test_multiline_cmd_is_rejected() -> None:
    text = (
        f"{GENERATED_MARKER}\ncases:\n- name: multiline\n"
        "  description: x\n  category: functional\n"
        "  cmd: |\n    echo a\n    echo b\n  timeout: 60\n"
    )
    assert "conda.case_multiline" in _codes(check_cases(text))


def test_version_reference_is_required() -> None:
    text = (
        f"{GENERATED_MARKER}\ncases:\n- name: no-version\n"
        "  description: x\n  category: functional\n"
        "  cmd: python3 -c \"print('ok')\"\n  timeout: 60\n"
    )
    assert "conda.cases_version_ref" in _codes(check_cases(text))


def test_help_or_ls_only_is_not_a_behavior_check() -> None:
    text = (
        f"{GENERATED_MARKER}\ncases:\n- name: shallow\n"
        "  description: x\n  category: functional\n"
        '  cmd: which demo && demo --help && echo "${PKG_VERSION}"\n'
        "  timeout: 60\n"
    )
    assert "conda.cases_no_behavior" in _codes(check_cases(text))
