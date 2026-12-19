#!/usr/bin/env python3
"""汇总本次运行里失败 job 的日志摘要，供 Issue 回写评论使用。

GitHub Actions 的失败细节只在网页日志里；把失败 job 的关键错误行摘出来
贴到 GitCode Issue 评论，处理人不必再翻整份运行日志。

只用标准库：finalize job 跑在 system python 上，不保证装了 requirements.txt。
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

_API_ROOT = "https://api.github.com"
_FAILED_CONCLUSIONS = {"failure", "cancelled", "timed_out"}
_MAX_JOBS = 6
_MAX_LINES_PER_JOB = 40
_MAX_CHARS_PER_JOB = 3000
_MAX_TOTAL_CHARS = 12000
_MAX_LINE_CHARS = 300
_TAIL_LINES = 20

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:.]+Z\s?")

# 内部链路归类仅用于挑选最后一轮结果，不展示给 Issue 读者。
_KIND_MARKERS = (
    ("Auto repair ", "修复"),
    ("Repair ", "修复"),
    ("Upgrade ", "升级"),
    ("Audit and fix ", "审计"),
)
_KIND_PRIORITY = {"修复": 3, "升级": 2, "审计": 1}
_ROUND_PARENT_RE = re.compile(r"^(?P<parent>.+?)\s*/\s*(?P<child>.+)$")
_ROUND_SUFFIX_RE = re.compile(r"\s*\(from run \d+\)$")


def display_job_name(name: object) -> str:
    """Hide internal round prefixes (升级/修复/审计) from Issue readers."""

    text = str(name or "")
    match = _ROUND_PARENT_RE.match(text)
    parsed = parse_job_round(text)
    if match is not None and parsed is not None:
        app = parsed[1]
        child = match.group("child").strip()
        return f"{app} / {child}" if child else app
    return text


def parse_job_round(name: object) -> tuple[str, str] | None:
    """Return (kind, app) for jobs produced by upgrade/repair/audit chains."""

    match = _ROUND_PARENT_RE.match(str(name or ""))
    if match is None:
        return None
    parent = _ROUND_SUFFIX_RE.sub("", match.group("parent").strip())
    for marker, label in _KIND_MARKERS:
        if parent.startswith(marker):
            app = parent[len(marker) :].strip()
            if app:
                return label, app
    return None


def select_final_round_jobs(jobs: list[dict]) -> list[dict]:
    """Keep only the last round (repair > upgrade > audit) per app.

    Unrelated jobs, such as scenario-one jobs whose names do not contain a
    round marker, are preserved.
    """

    allowed_ids: set[int] = set()
    parsed_groups: dict[str, dict[str, list[dict]]] = {}
    for job in jobs:
        parsed = parse_job_round(job.get("name"))
        if parsed is None:
            continue
        kind, app = parsed
        parsed_groups.setdefault(app, {}).setdefault(kind, []).append(job)
    for kinds in parsed_groups.values():
        final_kind = max(
            kinds,
            key=lambda kind: _KIND_PRIORITY.get(kind, 0),
        )
        for job in kinds[final_kind]:
            allowed_ids.add(id(job))
    unparsed_ids = {
        id(job) for job in jobs if parse_job_round(job.get("name")) is None
    }
    return [
        job
        for job in jobs
        if id(job) in allowed_ids or id(job) in unparsed_ids
    ]
# 明确的错误行优先；不够时再补 "failed/exit code" 之类的泛化行。
_STRONG_MARKERS = (
    "::error::",
    "##[error]",
    "traceback (most recent call last)",
    "modulenotfounderror",
    "importerror",
    "no such file or directory",
    "fatal:",
    "error:",
)
_WEAK_MARKERS = ("failed", "failure", "exit code")

# 日志偶尔会原样回显脚本自身（尤其是 composite action 的 run 块），例如：
#   echo "::error::git clone failed after ${CLONE_ATTEMPTS} attempts" >&2
# 这些模板行带 error/failed 字样，却只是源码、不是运行时输出；混进失败摘要
# 会把真正的失败点盖掉。
_UNEXPANDED_VAR_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*[^}]*\}")
_SHELL_SOURCE_RE = re.compile(
    r"^(?:echo|printf|exit|if|then|elif|else|fi|for|while|case|esac|done)\b"
)
# runner 会把 `python -c "..."` 的内联脚本原样回显；这类行不是运行输出。
_PYTHON_SOURCE_RE = re.compile(
    r'^(?:(?:"|\')?(?:import|from)\s+[A-Za-z_]|python3? -c\b)'
)

# docker/buildx 的探测与清理噪声：`buildx inspect` 找不到 builder 时会把
# `ERROR: no builder "..." found` 打到 stderr，`docker rm` 清理也会输出
# `Error: No such object`。它们与失败原因无关，却带 ERROR 字样，必须剔除。
_DOCKER_NOISE_RE = re.compile(
    r"^(?:"
    r'ERROR: no builder "[^"]*" found'
    r"|Error: No such object: .*"
    r"|Cleaning up orphan processes"
    r")$"
)
# 流水线自己打印的错误最贴近根因（如 `flow: error: runtime_test: ...`），
# 优先于构建日志里的 `#12 ... ERROR ...` 与 runner 噪声。
_PIPELINE_ERROR_RE = re.compile(
    r"^(?:flow: error:|\[flow\]\[[^\]]+\]\s+FAIL\b)"
)
_GENERIC_ERROR_RE = re.compile(
    r"^(?:##\[error\]Process completed with exit code \d+\.?|failed)$"
)
# BuildKit 把每条构建输出都加上 `#12 1.234 ` 前缀；这些行属于构建过程，
# 失败结论由 `ERROR: failed to solve` / `flow: error:` 给出。
_BUILDKIT_LINE_RE = re.compile(r"^#\d+\s")


def _is_script_source(line: str) -> bool:
    """判断一行是否是脚本源码回显，而非命令的真实输出。"""
    stripped = line.strip()
    if not stripped:
        return False
    # bash 执行时会展开变量；日志里仍保留 ${...} 说明这是源码文本。
    if _UNEXPANDED_VAR_RE.search(stripped):
        return True
    if _PYTHON_SOURCE_RE.match(stripped):
        return True
    return bool(_SHELL_SOURCE_RE.match(stripped))


def _is_noise(line: str) -> bool:
    """docker 探测/清理噪声，或流水线自己的 agent 动作日志。"""
    stripped = line.strip()
    if _DOCKER_NOISE_RE.match(stripped):
        return True
    return stripped.startswith("[flow][agent:")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch(url: str, token: str, *, follow: bool = True, timeout: int = 60) -> bytes:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "openeuler-docker-autopilot",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    if follow:
        response = urllib.request.urlopen(request, timeout=timeout)
    else:
        response = urllib.request.build_opener(_NoRedirect).open(
            request, timeout=timeout
        )
    with response:
        data = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
        return data


def list_jobs(repo: str, run_id: str, token: str) -> list[dict]:
    """返回本次运行的完整 job 列表（分页）。"""
    jobs: list[dict] = []
    page = 1
    while True:
        payload = json.loads(
            _fetch(
                f"{_API_ROOT}/repos/{repo}/actions/runs/{run_id}/jobs"
                f"?per_page=100&page={page}",
                token,
            )
        )
        batch = payload.get("jobs") or []
        jobs.extend(batch)
        if len(batch) < 100:
            return jobs
        page += 1


def list_failed_jobs(repo: str, run_id: str, token: str) -> list[dict]:
    return [
        job
        for job in list_jobs(repo, run_id, token)
        if job.get("conclusion") in _FAILED_CONCLUSIONS
    ]


def download_job_log(repo: str, job_id: int | str, token: str) -> str:
    """日志接口会 302 到签名地址；签名请求不能再带 Authorization。"""
    url = f"{_API_ROOT}/repos/{repo}/actions/jobs/{job_id}/logs"
    try:
        data = _fetch(url, token, follow=False)
    except urllib.error.HTTPError as error:
        location = error.headers.get("Location") if error.headers else None
        error.close()
        if error.code not in (301, 302, 303, 307, 308) or not location:
            raise
        data = _fetch(location, "", follow=True)
    return data.decode("utf-8", "replace")


def _clean(line: str) -> str:
    line = _ANSI_RE.sub("", line)
    line = _TIMESTAMP_RE.sub("", line)
    return line.rstrip()


def _matches(line: str, markers: tuple[str, ...]) -> bool:
    lowered = line.lower()
    return any(marker in lowered for marker in markers)


# 原始日志用 `##[section]Starting/Finishing: <step>` 给每个 step 分块。
_SECTION_START_RE = re.compile(r"^##\[section\]Starting:\s*(?P<name>.+?)\s*$")
_SECTION_FINISH_RE = re.compile(r"^##\[section\]Finishing:\s*(?P<name>.+?)\s*$")
# runner 自身的注记行，不含 `##[error]`（那是真正的失败信号）。
_RUNNER_NOISE_RE = re.compile(
    r"^##\[(?:debug|command|group|endgroup|section|warning)\]"
)


def _step_blocks(lines: list[str]) -> list[tuple[str, list[str]]]:
    """按 `##[section]` 标记把日志切成 (step 名, 行列表)。"""
    blocks: list[tuple[str, list[str]]] = []
    name = ""
    body: list[str] = []
    for line in lines:
        started = _SECTION_START_RE.match(line)
        if started:
            if name:
                blocks.append((name, body))
            name, body = started.group("name"), []
            continue
        finished = _SECTION_FINISH_RE.match(line)
        if finished:
            if name:
                blocks.append((name, body))
            name, body = "", []
            continue
        if name:
            body.append(line)
    if name:
        blocks.append((name, body))
    return blocks


def _last_failed_step_tail(lines: list[str], limit: int = _TAIL_LINES) -> list[str]:
    """最后一个含错误信号的 step 的尾部输出。

    像 `SystemExit` 这类报错没有 `error/failed` 字样，只靠标记挑行会漏掉；
    用失败 step 的尾部补齐，才能看到真正的失败原因。
    """
    for _name, body in reversed(_step_blocks(lines)):
        meaningful = [
            line
            for line in body
            if line
            and not _RUNNER_NOISE_RE.match(line)
            and not _is_script_source(line)
        ]
        if any(_matches(line, _STRONG_MARKERS) for line in meaningful):
            return meaningful[-limit:]
    return []


def excerpt(text: str) -> list[str]:
    """优先取流水线自己的错误行，其次取最后一个失败 step 的尾部。"""
    lines = [
        line
        for line in (_clean(item) for item in text.splitlines())
        if line and not _is_script_source(line) and not _is_noise(line)
    ]

    # `flow: error:` / `[flow][...] FAIL` 就是根因，直接采用；再补最后几条
    # 真正的错误行（`ERROR: failed to solve`、`AgentTimeoutError` 等），
    # 避免把构建输出和 runner 噪声混进摘要。
    pipeline_errors = [line for line in lines if _PIPELINE_ERROR_RE.match(line)]
    if pipeline_errors:
        picked: list[str] = []
        seen: set[str] = set()
        for line in pipeline_errors[-6:]:
            if line not in seen:
                seen.add(line)
                picked.append(line)
        details = [
            line
            for line in lines
            if _matches(line, _STRONG_MARKERS)
            and not _PIPELINE_ERROR_RE.match(line)
            and not _GENERIC_ERROR_RE.match(line)
            # 断言步骤会把同一份报告再以 ##[error] 打一遍，截断后只剩前缀
            and not line.startswith("##[error]")
            and not _BUILDKIT_LINE_RE.match(line)
            and line not in seen
        ]
        for line in details[-3:]:
            if line in seen:
                continue
            seen.add(line)
            picked.append(line)
        return [line[:_MAX_LINE_CHARS] for line in picked]

    picked = []
    seen = set()

    # 能定位到失败 step 时只看它：整份日志里的早先告警（如别的 step 的
    # `error:`）会把真正失败点挤掉。
    for line in _last_failed_step_tail(lines):
        if len(picked) >= _MAX_LINES_PER_JOB:
            break
        if line in seen or _RUNNER_NOISE_RE.match(line):
            continue
        seen.add(line)
        picked.append(line)

    if not picked:
        for line in lines:
            if len(picked) >= _MAX_LINES_PER_JOB:
                break
            if line in seen or not _matches(line, _STRONG_MARKERS):
                continue
            seen.add(line)
            picked.append(line)
        if len(picked) < 15:
            for line in lines:
                if len(picked) >= _MAX_LINES_PER_JOB:
                    break
                if line in seen or not _matches(line, _WEAK_MARKERS):
                    continue
                seen.add(line)
                picked.append(line)
    if not picked:
        stripped = [
            line for line in lines if not _RUNNER_NOISE_RE.match(line)
        ]
        picked = stripped[-_TAIL_LINES:]
    return [line[:_MAX_LINE_CHARS] for line in picked]


def _section(job: dict, lines: list[str], repo: str) -> str:
    raw_name = job.get("name") or f"job {job.get('id')}"
    name = display_job_name(raw_name)
    url = job.get("html_url") or f"https://github.com/{repo}"
    body = "\n".join(lines)
    if len(body) > _MAX_CHARS_PER_JOB:
        body = body[:_MAX_CHARS_PER_JOB] + "\n…（截断）"
    return f"**{name}**\n\n{url}\n\n```text\n{body}\n```"


def _failed_step_names(job: dict) -> list[str]:
    names: list[str] = []
    for step in job.get("steps") or []:
        if not isinstance(step, dict):
            continue
        conclusion = str(step.get("conclusion") or "")
        if conclusion not in _FAILED_CONCLUSIONS:
            continue
        name = str(step.get("name") or "").strip()
        if name and name not in names:
            names.append(name)
    return names


def _unavailable_section(job: dict, repo: str) -> str:
    raw_name = job.get("name") or f"job {job.get('id')}"
    name = display_job_name(raw_name)
    url = job.get("html_url") or f"https://github.com/{repo}"
    lines = [f"**{name}**", "", url, "", "日志暂不可用，请打开上面的运行链接查看。"]
    failed_steps = _failed_step_names(job)
    if failed_steps:
        lines.append(
            "- 失败步骤："
            + "、".join(f"`{step}`" for step in failed_steps[:5])
        )
    return "\n".join(lines)


def collect(repo: str, run_id: str, token: str) -> str:
    sections: list[str] = []
    used = 0
    failed_jobs = select_final_round_jobs(
        list_failed_jobs(repo, run_id, token)
    )
    for job in failed_jobs[:_MAX_JOBS]:
        try:
            lines = excerpt(download_job_log(repo, job["id"], token))
        except Exception as error:  # noqa: BLE001 - 单个 job 失败不影响其余摘要
            print(
                f"collect_failed_logs: log unavailable for "
                f"{job.get('name') or job.get('id')}: {error}",
                file=sys.stderr,
            )
            section = _unavailable_section(job, repo)
        else:
            section = _section(job, lines, repo)
        if used + len(section) > _MAX_TOTAL_CHARS:
            break
        sections.append(section)
        used += len(section)
    return "\n\n".join(sections)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    parser.add_argument("--output", required=True, help="写入失败摘要的 markdown 文件")
    args = parser.parse_args(argv)

    if not args.repo or not args.run_id:
        raise SystemExit("repo and run-id are required")
    if not args.token:
        raise SystemExit("token is required")

    summary = collect(args.repo, args.run_id, args.token)
    Path(args.output).write_text(summary, encoding="utf-8")
    print(f"collected {len(summary)} chars into {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
