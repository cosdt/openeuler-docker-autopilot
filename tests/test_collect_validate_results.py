"""双架构校验摘要行单测（不联网）。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.utils import collect_validate_results as results  # noqa: E402


def _job(
    name: str,
    *,
    conclusion: str = "success",
    status: str = "completed",
    start: str = "2026-12-14T10:00:00Z",
    end: str = "2026-12-14T10:12:34Z",
    steps: list[dict] | None = None,
) -> dict:
    return {
        "id": 1,
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "started_at": start,
        "completed_at": end,
        "steps": steps
        if steps is not None
        else [{"name": "Validate natively (x86_64)", "conclusion": "success"}],
    }


def test_successful_upgrade_renders_both_architectures():
    jobs = [
        _job("Upgrade vtk / Validate x86_64"),
        _job(
            "Upgrade vtk / Validate aarch64",
            end="2026-12-14T10:15:02Z",
        ),
    ]

    assert results.render_lines(jobs) == [
        "- `vtk`：x86_64 校验 12m34s，测试用例通过；"
        "aarch64 校验 15m02s，测试用例通过"
    ]


def test_repair_parent_name_loses_the_run_suffix():
    jobs = [_job("Repair vtk (from run 123) / Validate x86_64")]

    assert results.render_lines(jobs) == [
        "- `vtk`：x86_64 校验 12m34s，测试用例通过"
    ]


def test_runtime_test_failure_is_named_from_the_job_log():
    job = _job(
        "Auto repair vtk / Validate x86_64",
        conclusion="failure",
        steps=[{"name": "Validate natively (x86_64)", "conclusion": "failure"}],
    )

    lines = results.render_lines(
        [job],
        log_fetcher=lambda _job_id: "flow: PASS native_build\nflow: FAIL runtime_test: exit 1\n",
    )

    assert lines == ["- `vtk`：x86_64 校验 12m34s，测试用例失败"]


def test_build_failure_is_distinguished_from_a_test_failure():
    job = _job(
        "Audit and fix vtk / Validate aarch64",
        conclusion="failure",
        steps=[{"name": "Validate natively (aarch64)", "conclusion": "failure"}],
    )

    lines = results.render_lines(
        [job],
        log_fetcher=lambda _job_id: "flow: FAIL native_build: ERROR: failed to solve\n",
    )

    assert lines == ["- `vtk`：aarch64 校验 12m34s，构建失败"]


def test_failed_upload_after_a_passing_validation_keeps_the_test_result():
    job = _job(
        "Upgrade vtk / Validate x86_64",
        conclusion="failure",
        steps=[{"name": "Validate natively (x86_64)", "conclusion": "success"}],
    )

    assert results.render_lines([job]) == [
        "- `vtk`：x86_64 校验 12m34s，测试用例通过（后续步骤失败）"
    ]


def test_unfinished_validation_reports_no_completion():
    job = _job(
        "Upgrade vtk / Validate x86_64",
        status="in_progress",
        conclusion="",
        end="",
    )

    assert results.render_lines([job]) == ["- `vtk`：x86_64 校验，未完成"]


def test_skipped_validation_is_marked():
    job = _job("Upgrade vtk / Validate x86_64", conclusion="skipped")

    assert results.render_lines([job]) == ["- `vtk`：x86_64 校验，未执行"]


def test_non_validation_jobs_are_ignored():
    jobs = [
        _job("Upgrade vtk / Prepare vtk -> 9.3"),
        _job("Upgrade vtk / Open pull request"),
        _job("Summarize round"),
    ]

    assert results.render_lines(jobs) == []


def test_final_round_result_hides_internal_kinds_and_earlier_upgrade_round():
    jobs = [
        _job("Upgrade vtk / Validate x86_64", end="2026-12-14T11:00:00Z"),
        _job("Upgrade vtk / Validate aarch64", end="2026-12-14T11:00:00Z"),
        _job(
            "Auto repair vtk / Validate x86_64",
            conclusion="failure",
            steps=[{"name": "Validate natively (x86_64)", "conclusion": "failure"}],
        ),
        _job("Auto repair vtk / Validate aarch64"),
    ]

    lines = results.render_lines(
        jobs,
        log_fetcher=lambda _job_id: "flow: FAIL native_build: boom\n",
    )

    assert lines == [
        "- `vtk`：x86_64 校验 12m34s，构建失败；"
        "aarch64 校验 12m34s，测试用例通过"
    ]


def test_duration_formatting_covers_seconds_and_hours():
    assert results._format_duration(42) == "42s"
    assert results._format_duration(754) == "12m34s"
    assert results._format_duration(3725) == "1h02m"
