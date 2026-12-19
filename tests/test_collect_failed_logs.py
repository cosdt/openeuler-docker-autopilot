"""失败日志摘要收集单测（不联网）。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.utils import collect_failed_logs as logs  # noqa: E402


def test_excerpt_strips_ansi_timestamps_and_keeps_error_lines():
    text = (
        "\x1b[36;1m2026-11-24T12:35:05.2773059Z \x1b[0mRunning build\n"
        "2026-11-24T12:35:05.2773059Z Traceback (most recent call last):\n"
        '2026-11-24T12:35:05.2773059Z   File "flow.py", line 18, in <module>\n'
        "2026-11-24T12:35:05.2773059Z ModuleNotFoundError: "
        "No module named 'requests'\n"
        "2026-11-24T12:35:05.2773059Z ##[error]Process completed with exit code 1.\n"
    )

    lines = logs.excerpt(text)

    assert lines[0] == "Traceback (most recent call last):"
    assert any("ModuleNotFoundError" in line for line in lines)
    assert any(line.startswith("##[error]") for line in lines)
    assert all("2026-11-24T" not in line for line in lines)


def test_excerpt_falls_back_to_the_log_tail_without_error_markers():
    lines = logs.excerpt("\n".join(f"line {index}" for index in range(50)))

    assert lines == [f"line {index}" for index in range(30, 50)]


def test_excerpt_drops_echoed_script_templates():
    text = (
        '  echo "::error::git clone failed after ${CLONE_ATTEMPTS} attempts" >&2\n'
        "##[error]Process completed with exit code 1.\n"
        '  echo "::warning::git clone attempt ${attempt}/${CLONE_ATTEMPTS} '
        'failed, retrying in ${delay}s" >&2\n'
        "  exit 1\n"
    )

    lines = logs.excerpt(text)

    assert all("echo " not in line for line in lines)
    assert all("${" not in line for line in lines)
    assert "##[error]Process completed with exit code 1." in lines


def test_excerpt_keeps_real_output_that_mentions_commands():
    text = (
        "Cloning into 'source-repo'...\n"
        "fatal: unable to access 'https://gitcode.com/x.git/': "
        "Could not resolve host\n"
    )

    lines = logs.excerpt(text)

    assert any(line.startswith("Cloning into") or line.startswith("fatal:") for line in lines)
    assert all("${" not in line for line in lines)


def test_excerpt_falls_back_to_tail_after_dropping_templates():
    text = "\n".join(
        ['  echo "::error::failed ${VAR}" >&2'] * 40
    )

    assert logs.excerpt(text) == []


def test_excerpt_appends_tail_of_last_failed_step():
    text = "\n".join(
        [
            "##[section]Starting: Clone target repository",
            "Cloning into 'source-repo'...",
            "##[section]Finishing: Clone target repository",
            "##[section]Starting: Scan app list vs target repos",
            "tacker-horizon: 软件清单、docker 仓与 conda 仓里都没有这个应用",
            "##[error]Process completed with exit code 1.",
            "##[section]Finishing: Scan app list vs target repos",
            "##[section]Starting: Post Check out workflow source",
            "##[section]Finishing: Post Check out workflow source",
        ]
    )

    lines = logs.excerpt(text)

    assert any("软件清单" in line for line in lines)
    assert any(line.startswith("##[error]") for line in lines)
    assert all("Cloning into" not in line for line in lines)


def test_excerpt_uses_last_failed_step_only():
    text = "\n".join(
        [
            "##[section]Starting: First step",
            "error: first failure",
            "##[section]Finishing: First step",
            "##[section]Starting: Second step",
            "real second failure without marker",
            "##[error]Process completed with exit code 1.",
            "##[section]Finishing: Second step",
        ]
    )

    lines = logs.excerpt(text)

    assert any("second failure" in line for line in lines)
    assert all("first failure" not in line for line in lines)


def test_excerpt_without_error_markers_uses_last_failed_step_tail():
    text = "\n".join(
        [
            "##[section]Starting: First step",
            "first output",
            "##[section]Finishing: First step",
            "##[section]Starting: Second step",
            "second output line",
            "##[section]Finishing: Second step",
        ]
    )

    lines = logs.excerpt(text)

    assert lines[-1] == "second output line"


def test_excerpt_caps_very_long_lines():
    lines = logs.excerpt("error: " + "x" * 1000)

    assert len(lines[0]) == logs._MAX_LINE_CHARS


def test_collect_renders_one_section_per_failed_job(monkeypatch):
    monkeypatch.setattr(
        logs,
        "list_failed_jobs",
        lambda repo, run_id, token: [
            {
                "id": 1,
                "name": "Upgrade folly / Validate x86_64",
                "html_url": "https://github.com/o/r/actions/runs/9/job/1",
            }
        ],
    )
    monkeypatch.setattr(
        logs,
        "download_job_log",
        lambda repo, job_id, token: "2026-11-24T00:00:00.0Z ##[error]boom\n",
    )

    text = logs.collect("o/r", "9", "token")

    assert text.startswith("**folly / Validate x86_64**")
    assert "https://github.com/o/r/actions/runs/9/job/1" in text
    assert "##[error]boom" in text


def test_collect_only_keeps_last_round_failed_jobs(monkeypatch):
    failed_jobs = [
        {
            "id": 1,
            "name": "Upgrade 3fs / Validate aarch64",
            "html_url": "https://github.com/o/r/actions/runs/9/job/1",
        },
        {
            "id": 2,
            "name": "Auto repair 3fs / Validate x86_64",
            "html_url": "https://github.com/o/r/actions/runs/9/job/2",
        },
    ]
    monkeypatch.setattr(
        logs,
        "list_failed_jobs",
        lambda repo, run_id, token: failed_jobs,
    )

    def fake_download(repo, job_id, token):
        if job_id == 1:
            return "error: upgrade round failure\n"
        return "error: repair round failure\n"

    monkeypatch.setattr(logs, "download_job_log", fake_download)

    text = logs.collect("o/r", "9", "token")

    assert "**3fs / Validate x86_64**" in text
    assert "3fs: Validate" not in text
    assert "Auto repair" not in text
    assert "Upgrade 3fs" not in text
    assert "repair round failure" in text
    assert "upgrade round failure" not in text


def test_select_final_round_jobs_preserves_unrelated_scenario_one_jobs():
    jobs = [
        {"id": 1, "name": "Create kvrocks image"},
        {"id": 2, "name": "Prepare kvrocks"},
        {"id": 3, "name": "Upgrade vtk / Validate x86_64"},
        {"id": 4, "name": "Auto repair vtk / Validate x86_64"},
    ]
    selected = logs.select_final_round_jobs(jobs)
    assert [job["id"] for job in selected] == [1, 2, 4]


def test_collect_survives_a_job_whose_log_cannot_be_downloaded(monkeypatch):
    monkeypatch.setattr(
        logs,
        "list_failed_jobs",
        lambda repo, run_id, token: [
            {
                "id": 1,
                "name": "broken",
                "html_url": "u1",
                "steps": [
                    {"name": "Validate natively (x86_64)", "conclusion": "failure"}
                ],
            },
            {"id": 2, "name": "ok", "html_url": "u2"},
        ],
    )

    def fake_download(repo, job_id, token):
        if job_id == 1:
            raise RuntimeError("HTTP Error 404: The specified blob does not exist")
        return "error: real failure\n"

    monkeypatch.setattr(logs, "download_job_log", fake_download)

    text = logs.collect("o/r", "9", "token")

    assert "日志暂不可用" in text
    assert "HTTP Error 404" not in text
    assert "The specified blob does not exist" not in text
    assert "失败步骤" in text
    assert "Validate natively (x86_64)" in text
    assert "**ok**" in text


def test_excerpt_prefers_pipeline_error_and_drops_docker_noise():
    text = "\n".join(
        [
            'ERROR: no builder "oe-e2e-1-atlas-x86-64-builder" found',
            "#9 44.54 Detecting the current branch failed: "
            "fatal: ref HEAD is not a symbolic ref",
            "FATAL: Atlas did not become ready within 360s",
            "[flow][native:x86_64] FAIL runtime_test: test_sh: "
            "FATAL: Atlas did not become ready within 360s",
            "Error: No such object: oe-e2e-1-atlas-x86-64-runtime-test",
            "[flow][native:x86_64] FAIL validation: runtime_test: "
            "FATAL: Atlas did not become ready within 360s",
            "flow: error: runtime_test: FATAL: Atlas did not become ready within 360s",
            "##[error]Process completed with exit code 2.",
            "##[error]Process completed with exit code 1.",
            '[flow][agent:upgrade_fixer] ACTION tool=bash command="grep ..." '
            "status=completed exit=0",
        ]
    )

    lines = logs.excerpt(text)

    assert lines[0] == (
        "[flow][native:x86_64] FAIL runtime_test: test_sh: "
        "FATAL: Atlas did not become ready within 360s"
    )
    assert any(line.startswith("flow: error: runtime_test") for line in lines)
    assert not any("no builder" in line for line in lines)
    assert not any("No such object" in line for line in lines)
    assert not any(line.startswith("#9 ") for line in lines)
    assert not any("[flow][agent:" in line for line in lines)


def test_excerpt_prefers_pipeline_error_over_buildkit_output():
    text = "\n".join(
        [
            "#12 237.8 ERROR: /root/.cache/bazel/BUILD:368:11: "
            "Compiling src/bthread/errno.cpp failed: (Exit 1)",
            '#12 239.3 /usr/include/sys/cdefs.h:331:60: error: '
            'macro "__has_attribute" requires an identifier',
            'ERROR: failed to solve: process "/bin/sh -c ..." '
            "did not complete successfully: exit code: 1",
            'ERROR: failed to solve: process "/bin/sh -c ..." '
            "did not complete successfully: exit code: 1",
            'flow: error: native_build: #0 building with "oe-e2e-1-curve-x86-64-builder" '
            "instance using docker-container driver",
        ]
    )

    lines = logs.excerpt(text)

    assert lines[0].startswith("flow: error: native_build:")
    assert (
        sum("ERROR: failed to solve" in line for line in lines) == 1
    )


def test_excerpt_keeps_agent_timeout_traceback_without_pipeline_error():
    text = "\n".join(
        [
            '[flow][agent:upgrade_auditor] ACTION tool=bash command="cat ..." '
            "status=completed exit=0",
            "Traceback (most recent call last):",
            '  File "flow.py", line 10, in <module>',
            "scripts.lib.agent_runtime.AgentTimeoutError: "
            "OpenCode upgrade_auditor timed out after 1800.1s",
        ]
    )

    lines = logs.excerpt(text)

    assert any("AgentTimeoutError" in line for line in lines)
    assert all("[flow][agent:" not in line for line in lines)
