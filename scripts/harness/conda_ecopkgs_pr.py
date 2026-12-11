#!/usr/bin/env python3
"""给 openEuler conda-ecopkgs 仓提交「新增版本支持」或「补充功能测试」PR。

对每个升级项，在 ``packages/<pkg>/supported-versions.yml`` 里登记
``<os_version>`` 下新增的 conda 包版本与架构：

- 已有该 openEuler 版本段：追加到段尾；
- 没有该段：在文件末尾新建；
- 版本已存在则跳过（分支为空时不提交、不建 PR）。

登记前先查 ``package.yml`` 声明的上游渠道：``linux-64`` / ``linux-aarch64``
必须有该版本产物，缺任何一个就跳过登记，但不影响测试用例的补全。

测试用例 ``packages/<pkg>/tests/cases.yml`` 与版本登记解耦：

- 文件缺失，或只含通用模板的两条基线用例时，调用 Agent 生成包级功能用例；
- Agent 失败/超时/静态契约不通过时回退到两条通用用例（非阻断）；
- 已有人工维护的用例不动；任何情况下 ``packages/<pkg>`` 不存在都跳过。

``--cases-only`` 模式只补 ``tests/cases.yml``，不登记新版本，用于「版本无法
升级」但仍需补测试的包。两种模式都会顺带清理已被正式版取代的预发布记录：
目标仓按“最新已登记版本”验证 tests 变更，而它们的排序会把 ``3.15.0rc2`` 排在
``3.15.2`` 之前，导致每次改用例都去装一个需要额外 label 才能解析的 rc 包。

登记后按包切独立分支、推送到 fork，并调用 GitCode API 创建 PR；目标仓已有
同 head 的 open PR 时直接跳过，保证重跑幂等。

输入: --repo <conda-ecopkgs 克隆> --items '<json>' / --items-file
环境: GITCODE_TOKEN, GITCODE_FORK_REPO, GIT_COMMIT_NAME/EMAIL,
      AI_API_KEY/DEEPSEEK_API_KEY, OPENCODE_BIN
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests
import yaml

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.lib import ai_provider  # noqa: E402
from scripts.lib.agent_runtime import run_agent  # noqa: E402
from scripts.lib.ci_gitcode_api import (  # noqa: E402
    create_pull_request,
    find_any_pr_by_head_branch,
)
from scripts.lib.conda_test_contract import (  # noqa: E402
    GENERATED_MARKER,
    check_cases,
    is_auto_generated,
    is_baseline_only,
)
from scripts.lib.stage_common import (  # noqa: E402
    agent_prompt_file,
    log_stage,
)

DEFAULT_TARGET_REPO = "openeuler/conda-ecopkgs"
DEFAULT_TARGET_BRANCH = "master"
VERSION_INDENT = " " * 4
ARCH_INDENT = " " * 8


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail[:2000]}")
    return completed


def branch_name(item: dict) -> str:
    package = item["package"]
    version = str(item.get("version") or "").strip()
    if not version:
        # 只补测试用例时没有目标版本，按包固定分支，重跑幂等。
        return f"auto/tests/{package}"
    slug = re.sub(r"[^a-z0-9]+", "", str(item.get("os_version") or "").lower())
    return f"auto/upgrade/{package}-{version}-{slug}"


ANACONDA_API = "https://api.anaconda.org/package/{channel}/{package}"
ARCH_SUBDIRS = {"x86_64": "linux-64", "aarch64": "linux-aarch64"}
# 包目录缺少 cases.yml 时补的通用功能用例超时（秒）。
_GENERIC_CASE_TIMEOUT = {"installed-version": 60, "package-integrity": 120}
# 单包 AI 生成用例的超时（秒），可用 CONDA_CASES_TIMEOUT 覆盖。
_DEFAULT_CASES_TIMEOUT = 900


class UpstreamIndexError(RuntimeError):
    """上游 conda 渠道索引不可用时抛出，调用方不应放行 PR。"""


def _file_subdir(entry: dict) -> str:
    subdir = str((entry.get("attrs") or {}).get("subdir") or "").strip()
    if subdir:
        return subdir
    basename = str(entry.get("basename") or "")
    return basename.split("/", 1)[0] if "/" in basename else ""


def missing_artifacts(index: dict, *, version: str, arches: list[str]) -> list[str]:
    """返回上游索引里缺少 ``version`` 产物的架构列表（空表示齐全）。"""
    available = {
        (str(entry.get("version") or ""), _file_subdir(entry))
        for entry in index.get("files") or []
    }
    missing: list[str] = []
    for arch in arches:
        subdir = ARCH_SUBDIRS.get(arch)
        if subdir is None or (version, subdir) not in available:
            missing.append(arch)
    return missing


def fetch_package_index(channel: str, package: str, *, timeout: int = 30) -> dict:
    """读取 anaconda.org 的包索引（conda-forge / bioconda / main 均适用）。"""
    url = ANACONDA_API.format(channel=channel, package=package)
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as error:
        raise UpstreamIndexError(f"{channel}/{package} 上游索引查询失败：{error}") from error
    if not isinstance(payload, dict):
        raise UpstreamIndexError(f"{channel}/{package} 上游索引返回格式异常")
    return payload


def verify_upstream(
    *, channel: str, package: str, version: str, arches: list[str]
) -> list[str]:
    """校验上游渠道有 ``version`` 的对应架构产物，返回缺失的架构。"""
    index = fetch_package_index(channel, package)
    return missing_artifacts(index, version=version, arches=arches)


def _package_channel(repo_dir: Path, package: str) -> str:
    package_yml = repo_dir / "packages" / package / "package.yml"
    if not package_yml.is_file():
        return ""
    try:
        meta = yaml.safe_load(package_yml.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return ""
    return str(meta.get("channel") or "").strip() if isinstance(meta, dict) else ""


def _load_channel(repo_dir: Path, package: str) -> str:
    package_yml = repo_dir / "packages" / package / "package.yml"
    if not package_yml.is_file():
        raise SystemExit(f"conda-ecopkgs 里没有 packages/{package}/package.yml")
    channel = _package_channel(repo_dir, package)
    if not channel:
        raise SystemExit(f"packages/{package}/package.yml 缺少 channel，无法校验上游产物")
    return channel


def cases_yaml(package: str) -> str:
    """生成 packages/<pkg>/tests/cases.yml 的内容。

    只放不依赖具体软件的命令：安装版本核对 + 包文件完整性，对所有包都成立。
    """
    cases = [
        {
            "name": "installed-version",
            "description": f"已安装的 {package} 版本必须等于申报版本",
            "category": "functional",
            "cmd": f'ls "$CONDA_PREFIX/conda-meta/{package}-${{PKG_VERSION}}-"*.json',
            "timeout": _GENERIC_CASE_TIMEOUT["installed-version"],
        },
        {
            "name": "package-integrity",
            "description": "conda 元数据登记的包内文件必须完整落盘",
            "category": "functional",
            "cmd": (
                'python3 -c "import glob,json,os,sys; '
                "p=os.environ['CONDA_PREFIX']; "
                f"m=glob.glob(os.path.join(p,'conda-meta','{package}-'"
                "+os.environ['PKG_VERSION']+'-*.json')); "
                "f=json.load(open(m[0]))['files']; "
                "missing=[x for x in f if not os.path.lexists(os.path.join(p,x))]; "
                "print('checked',len(f),'files; missing',len(missing)); "
                "[print('missing',x) for x in missing[:20]]; "
                'sys.exit(1 if missing else 0)"'
            ),
            "timeout": _GENERIC_CASE_TIMEOUT["package-integrity"],
        },
    ]
    body = yaml.safe_dump(
        {"cases": cases},
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=10000,
    )
    return f"{GENERATED_MARKER}\n# 由 openEuler Docker 自动升级流水线生成\n" + body


def _cases_need_write(existing: str) -> bool:
    """缺文件，或仅有通用模板两条基线用例时才需要（重新）生成。"""
    if not existing.strip():
        return True
    return is_auto_generated(existing) and is_baseline_only(existing)


def _package_meta(repo_dir: Path, package: str) -> str:
    package_yml = repo_dir / "packages" / package / "package.yml"
    if not package_yml.is_file():
        return ""
    return package_yml.read_text(encoding="utf-8", errors="replace")


def generate_cases(
    *,
    repo_dir: Path,
    item: dict,
    existing: str,
    api_key: str,
    executable: Path,
    timeout: int,
) -> str:
    """让 Agent 生成包级 cases.yml；失败时返回空串，由调用方回退到通用模板。"""
    package = item["package"]
    contract = {
        "package": package,
        "version": str(item.get("version") or ""),
        "os_version": str(item.get("os_version") or ""),
        "arches": [str(arch) for arch in item.get("arches") or []],
        "channel": str(item.get("channel") or ""),
        "package_yml": _package_meta(repo_dir, package),
        "existing_cases": existing,
    }
    prompt = Path(agent_prompt_file("conda-testgen-creator")).read_text(
        encoding="utf-8"
    )
    prompt += (
        "\n\n## Immutable task contract\n\n"
        + json.dumps(contract, ensure_ascii=False, indent=2)
        + "\n"
    )
    rel = f"packages/{package}/tests/cases.yml"
    try:
        run_agent(
            executable=Path(executable),
            role="conda_testgen_creator",
            prompt=prompt,
            workspace=repo_dir,
            api_key=api_key,
            required_keys=("success", "cases_path", "summary"),
            timeout=timeout,
        )
    except Exception as error:  # noqa: BLE001 - 生成失败必须可降级
        log_stage(
            "conda-pr",
            f"{package}: 生成测试用例失败 {type(error).__name__}: {error}",
        )
        _reset_workspace(repo_dir)
        return ""

    path = repo_dir / rel
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    # Agent 只允许写这一个文件：其余改动全部还原。
    _reset_workspace(repo_dir)
    if not text.strip():
        log_stage("conda-pr", f"{package}: Agent 未产出 {rel}")
        return ""
    findings = check_cases(text)
    if findings:
        detail = "；".join(finding["code"] for finding in findings)
        log_stage("conda-pr", f"{package}: 生成的 {rel} 未通过静态契约：{detail}")
        return ""
    return text


def _reset_workspace(repo_dir: Path) -> None:
    _git(repo_dir, "checkout", "--", ".", check=False)
    _git(repo_dir, "clean", "-fd", check=False)


def _resolve_cases(
    *, repo_dir: Path, item: dict, existing: str, channel: str
) -> str:
    """返回要写入的 cases.yml；AI 不可用时回退到通用模板。"""
    package = item["package"]
    api_key = ai_provider.api_key()
    executable = os.environ.get("OPENCODE_BIN") or shutil.which("opencode")
    if api_key and executable:
        timeout = int(
            _env("CONDA_CASES_TIMEOUT", str(_DEFAULT_CASES_TIMEOUT))
            or _DEFAULT_CASES_TIMEOUT
        )
        generated = generate_cases(
            repo_dir=repo_dir,
            item={**item, "channel": channel},
            existing=existing,
            api_key=api_key,
            executable=Path(executable),
            timeout=timeout,
        )
        if generated:
            return generated
        log_stage("conda-pr", f"{package}: 回退到通用功能用例模板")
    else:
        log_stage(
            "conda-pr",
            f"{package}: 未配置 AI（AI_API_KEY/OPENCODE_BIN），使用通用功能用例模板",
        )
    return cases_yaml(package)


def _yaml_version_key(version: str) -> str:
    """版本号可能被 YAML 解析成数字（如 4.4 -> float），这类键必须加引号。"""
    parsed = yaml.safe_load(f"key: {version}")
    if isinstance(parsed, dict) and isinstance(parsed.get("key"), str):
        return version
    return f'"{version}"'


_PRERELEASE_TAIL_RE = re.compile(
    r"^(?P<core>[0-9][0-9A-Za-z._+-]*?)[-._]?"
    r"(?P<mark>alpha|beta|preview|pre|dev|snapshot|rc|a|b)(?P<num>\d*)$",
    re.IGNORECASE,
)


def prerelease_core(version: str) -> str:
    """``3.15.0rc2`` -> ``3.15.0``；不是预发布版本时返回空串。"""
    match = _PRERELEASE_TAIL_RE.match(str(version or "").strip())
    if not match:
        return ""
    return match.group("core")


def _numeric_core_key(core: str) -> tuple[int, ...] | None:
    tokens = [token for token in re.split(r"[^0-9]+", core) if token]
    if not tokens:
        return None
    return tuple(int(token) for token in tokens)


def _section_bounds(lines: list[str], os_version: str) -> tuple[int, int] | None:
    header = f"{os_version}:"
    start = next((i for i, line in enumerate(lines) if line.rstrip() == header), None)
    if start is None:
        return None
    end = len(lines)
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line.strip() and not line.startswith((" ", "\t")):
            end = index
            break
    return start, end


def _version_blocks(
    lines: list[str], start: int, end: int
) -> list[tuple[int, int, str]]:
    """返回段内 (块起始, 块结束, 版本号)；块 = 版本键行 + 其架构行。"""
    keys: list[int] = [
        index
        for index in range(start + 1, end)
        if lines[index].startswith(VERSION_INDENT)
        and not lines[index].startswith(ARCH_INDENT)
        and lines[index].rstrip().endswith(":")
    ]
    blocks: list[tuple[int, int, str]] = []
    for position, index in enumerate(keys):
        block_end = keys[position + 1] if position + 1 < len(keys) else end
        # 块之间的空行属于分隔符，留在原处。
        while block_end > index + 1 and not lines[block_end - 1].strip():
            block_end -= 1
        raw = lines[index].strip()[:-1].strip().strip("\"'")
        blocks.append((index, block_end, raw))
    return blocks


def remove_superseded_prereleases(
    text: str, *, os_version: str
) -> tuple[str, list[str]]:
    """删掉同段内已被正式版取代的预发布记录，返回 (新文本, 删掉的版本)。

    目标仓对「只改 tests」的 PR 验证 ``latest_supported_version()`` 选出的版本，
    而它的排序把字母段排在数字之后，``3.15.0rc2`` 会压过 ``3.15.1``/``3.15.2``。
    只要同段已有同版本线的正式版，预发布记录就没有继续保留的价值，留着只会让
    每次改用例都去装一个需要额外 channel label 才能解析的 rc 包。
    """
    lines = text.splitlines()
    bounds = _section_bounds(lines, os_version)
    if bounds is None:
        return text, []
    start, end = bounds
    blocks = _version_blocks(lines, start, end)
    releases = [
        key
        for _, _, raw in blocks
        if not prerelease_core(raw)
        for key in [_numeric_core_key(raw)]
        if key is not None
    ]
    if not releases:
        return text, []

    removed: list[str] = []
    drop: set[int] = set()
    for index, block_end, raw in blocks:
        core = prerelease_core(raw)
        if not core:
            continue
        core_key = _numeric_core_key(core)
        if core_key is None or not any(release >= core_key for release in releases):
            continue
        removed.append(raw)
        drop.update(range(index, block_end))

    if not drop:
        return text, []
    kept = [line for index, line in enumerate(lines) if index not in drop]
    # 被删块两侧的分隔空行可能叠在一起，收敛成一个。
    compacted: list[str] = []
    for line in kept:
        if not line.strip() and compacted and not compacted[-1].strip():
            continue
        compacted.append(line)
    return "\n".join(compacted) + ("\n" if text.endswith("\n") else ""), removed


def upsert_version(
    text: str, *, os_version: str, version: str, arches: list[str]
) -> tuple[str, bool]:
    """返回 (新文本, 是否有改动)；段内已有同版本时原样返回。"""
    lines = text.splitlines()
    header = f"{os_version}:"
    block = [f"{VERSION_INDENT}{_yaml_version_key(version)}:"] + [
        f"{ARCH_INDENT}- {arch}" for arch in arches
    ]

    start = next((i for i, line in enumerate(lines) if line.rstrip() == header), None)
    if start is None:
        body = list(lines)
        if body and body[-1].strip():
            body.append("")
        return "\n".join(body + [header] + block) + "\n", True

    end = len(lines)
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line.strip() and not line.startswith((" ", "\t")):
            end = index
            break

    existing_keys = {f"{version}:", f'"{version}":', f"'{version}':"}
    if any(line.strip() in existing_keys for line in lines[start:end]):
        return text, False

    insert_at = end
    while insert_at > start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    out = lines[:insert_at] + block + lines[insert_at:]
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), True


def pr_body(
    item: dict,
    *,
    channel: str,
    with_cases: bool,
    registered: bool = True,
    register_skipped: str = "",
    run_url: str = "",
    pruned: list[str] | None = None,
) -> str:
    arches = "、".join(str(arch) for arch in item.get("arches") or [])
    if registered:
        lines = [
            f"本 PR 把 **{item['package']}** 升级到上游 **{item['version']}**"
            f"（openEuler `{item['os_version']}`）。",
            "",
            "## 变更",
            "",
            f"- 在 `packages/{item['package']}/supported-versions.yml` 新增 "
            f"`{item['version']}` 版本记录（{arches}）；",
        ]
        if channel:
            lines.append(f"- 已在 `{channel}` 渠道确认该版本存在 {arches} 产物；")
        lines.append("- 仅新增版本记录，不删除任何已有版本信息。")
    else:
        lines = [
            f"本 PR 为 **{item['package']}** 补充功能测试"
            f"（openEuler `{item['os_version']}`）。",
            "",
            "## 变更",
            "",
            f"- 新增/更新 `packages/{item['package']}/tests/cases.yml`，"
            "不改动 `supported-versions.yml`；",
        ]
        if register_skipped:
            lines.append(f"- 本次未登记版本：{register_skipped}；")
    if pruned:
        listed = "、".join(f"`{version}`" for version in pruned)
        lines.append(
            f"- 移除同段已被正式版取代的预发布记录：{listed}"
            "（目标仓把 rc 排在正式版之后，残留记录会让每次改用例都去装"
            "需要额外 channel label 的预发布包）；"
        )
    lines += ["", "## 功能测试", ""]
    if with_cases:
        lines.append(
            "- 补充 `tests/cases.yml`：由 Agent 依据 package.yml 与上游行为生成包级"
            "功能用例；生成失败时回退为「安装版本核对 + 包文件完整性」通用用例。"
        )
    else:
        lines.append("- 本次未改动 `tests/cases.yml`，沿用已有功能测试用例。")
    if run_url:
        lines += [
            "",
            f"> 流水线运行记录：[查看本次 GitHub Actions 运行]({run_url})",
        ]
    lines.append("")
    return "\n".join(lines)


def _write_pr(
    *,
    repo_dir: Path,
    item: dict,
    target_repo: str,
    base_branch: str,
    fork_repo: str,
    push_url: str,
    token: str,
    dry_run: bool,
    cases_only: bool = False,
    fallbacks: list[dict] | None = None,
    run_url: str = "",
) -> str:
    package = item["package"]
    version = str(item.get("version") or "")
    os_version = str(item.get("os_version") or "")
    arches = [str(arch) for arch in item.get("arches") or []]

    package_dir = repo_dir / "packages" / package
    if not package_dir.is_dir():
        log_stage("conda-pr", f"{package}: conda 仓没有 packages/{package}，跳过")
        return ""
    yml_path = package_dir / "supported-versions.yml"
    cases_path = package_dir / "tests" / "cases.yml"

    updated = ""
    registered = False
    pruned: list[str] = []
    channel = ""
    if yml_path.is_file():
        original = yml_path.read_text(encoding="utf-8")
        if not cases_only:
            updated, registered = upsert_version(
                original, os_version=os_version, version=version, arches=arches
            )
        # 目标仓按“最新已登记版本”验证 tests 变更；同段正式版已存在时，
        # 残留的 rc 记录会被排序选成“最新”，让每次改用例都装不上那个包。
        updated, pruned = remove_superseded_prereleases(
            updated or original, os_version=os_version
        )
    elif not cases_only:
        raise SystemExit(f"conda-ecopkgs 里没有 packages/{package}/supported-versions.yml")

    existing_cases = (
        cases_path.read_text(encoding="utf-8") if cases_path.is_file() else ""
    )
    write_cases = _cases_need_write(existing_cases)
    branch = branch_name(item)
    if not registered and not pruned and not write_cases:
        log_stage("conda-pr", f"{package} {version}@{os_version} 已登记且已有用例，跳过")
        return ""

    register_skipped = ""
    if registered:
        channel = _load_channel(repo_dir, package)
        missing = verify_upstream(
            channel=channel, package=package, version=version, arches=arches
        )
        if missing:
            detail = "、".join(
                f"{arch}({ARCH_SUBDIRS.get(arch, '未知架构')})" for arch in missing
            )
            log_stage(
                "conda-pr",
                f"{package} {version}@{os_version}: {channel} 渠道缺 {detail} 产物，"
                "跳过版本登记",
            )
            if fallbacks is not None:
                # 渠道缺产物时版本无法登记，交给上层回退到 docker 仓新建镜像。
                fallbacks.append(
                    {
                        "name": str(item.get("name") or package),
                        "package": package,
                        "version": version,
                        "os_version": os_version,
                        "arches": arches,
                        "channel": channel,
                        "missing": missing,
                        "reason": f"{channel} 渠道缺 {detail} 产物",
                        "source_url": str(item.get("source_url") or "").strip(),
                        "docker": dict(item.get("docker") or {}),
                    }
                )
            registered = False
            register_skipped = f"`{channel}` 渠道缺 {detail} 产物"
            if not write_cases:
                return ""

    if registered:
        parsed = yaml.safe_load(updated) or {}
        if version not in (parsed.get(os_version) or {}):
            raise SystemExit(f"{package}: 写入后 YAML 校验失败（{os_version}/{version}）")

    supported_changed = registered or bool(pruned)

    cases_text = ""
    if write_cases:
        cases_text = _resolve_cases(
            repo_dir=repo_dir,
            item=item,
            existing=existing_cases,
            channel=channel or _package_channel(repo_dir, package),
        )
        if cases_text.strip() == existing_cases.strip():
            write_cases = False

    if not supported_changed and not write_cases:
        log_stage("conda-pr", f"{package}: 用例与现有内容一致，跳过")
        return ""

    if dry_run:
        targets = []
        if supported_changed:
            targets.append("supported-versions.yml")
        if write_cases:
            targets.append("tests/cases.yml")
        log_stage(
            "conda-pr",
            f"{package}: dry-run，跳过推送（branch={branch}，改动={','.join(targets)}）",
        )
        if supported_changed:
            print(updated)
        if write_cases:
            print(cases_text)
        return ""

    _git(repo_dir, "fetch", "origin", base_branch)
    _git(repo_dir, "checkout", "-B", branch, f"origin/{base_branch}")
    if supported_changed:
        yml_path.write_text(updated, encoding="utf-8")
        _git(repo_dir, "add", str(yml_path.relative_to(repo_dir)))
    if write_cases:
        cases_path.parent.mkdir(parents=True, exist_ok=True)
        cases_path.write_text(cases_text, encoding="utf-8")
        _git(repo_dir, "add", str(cases_path.relative_to(repo_dir)))
    subject = (
        f"feat({package}): add {version} support for {os_version}"
        if registered
        else f"test({package}): add functional test cases"
    )
    if registered and write_cases:
        subject += " with tests"
    if pruned and not registered:
        subject += f"; drop superseded prerelease {', '.join(pruned)}"
    _git(
        repo_dir,
        "-c", f"user.name={_env('GIT_COMMIT_NAME', 'openeuler-bot')}",
        "-c", f"user.email={_env('GIT_COMMIT_EMAIL', 'bot@openeuler.org')}",
        "commit",
        "-m", subject,
    )
    _git(repo_dir, "push", push_url, f"+refs/heads/{branch}:refs/heads/{branch}")
    log_stage("conda-pr", f"{package}: pushed {branch} -> {fork_repo}")

    existing = find_any_pr_by_head_branch(target_repo, branch, token, open_only=True)
    if existing:
        url = str(existing.get("web_url") or existing.get("html_url") or "")
        log_stage("conda-pr", f"{package}: PR 已存在 {url}")
        return url

    head = f"{fork_repo.split('/')[0]}:{branch}" if fork_repo != target_repo else branch
    if registered:
        title = f"【自动升级】{package} {version}"
    else:
        title = f"【自动升级】{package} 功能测试"
    pr = None
    for attempt in range(3):
        try:
            pr = create_pull_request(
                target_repo,
                head,
                base_branch,
                title,
                pr_body(
                    item,
                    channel=channel,
                    with_cases=write_cases,
                    registered=registered,
                    register_skipped=register_skipped,
                    run_url=run_url,
                    pruned=pruned,
                ),
                token,
            )
            break
        except Exception as error:  # fork 分支同步有延迟，重试
            if attempt == 2:
                raise
            log_stage("conda-pr", f"{package}: 建 PR 重试 {attempt + 1}（{error}）")
            time.sleep(10)
    url = str((pr or {}).get("web_url") or (pr or {}).get("html_url") or "")
    log_stage("conda-pr", f"{package}: PR created {url}")
    return url


def run(
    *,
    repo_dir: Path,
    items: list[dict],
    target_repo: str,
    base_branch: str,
    fork_repo: str,
    token: str,
    dry_run: bool = False,
    cases_only: bool = False,
    fallback_out: Path | None = None,
    run_url: str = "",
) -> int:
    if not dry_run and not token:
        raise SystemExit("GITCODE_TOKEN is required to push and open PRs")
    push_url = f"https://oauth2:{token}@gitcode.com/{fork_repo}.git"
    failed = 0
    fallbacks: list[dict] = []
    for item in items:
        required = ("package",)
        if not cases_only:
            required += ("version", "os_version", "arches")
        for field in required:
            if not item.get(field):
                raise SystemExit(f"升级项缺少 {field}: {item!r}")
        try:
            _write_pr(
                repo_dir=repo_dir,
                item=item,
                target_repo=target_repo,
                base_branch=base_branch,
                fork_repo=fork_repo,
                push_url=push_url,
                token=token,
                dry_run=dry_run,
                cases_only=cases_only,
                fallbacks=fallbacks,
                run_url=run_url,
            )
        except Exception as error:
            failed += 1
            log_stage("conda-pr", f"{item.get('package')}: 失败 {error}")
    if fallback_out is not None:
        fallback_out.parent.mkdir(parents=True, exist_ok=True)
        fallback_out.write_text(
            json.dumps(fallbacks, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        log_stage(
            "conda-pr",
            f"渠道缺产物回退项 {len(fallbacks)} 个 -> {fallback_out}",
        )
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="conda-ecopkgs 克隆目录")
    parser.add_argument("--items", default="", help="升级项 JSON 数组")
    parser.add_argument("--items-file", default="", help="从文件读取升级项 JSON")
    parser.add_argument("--target-repo", default=DEFAULT_TARGET_REPO)
    parser.add_argument("--base", default=DEFAULT_TARGET_BRANCH)
    parser.add_argument("--fork-repo", required=True, help="推送用的 fork（owner/repo）")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--cases-only",
        action="store_true",
        help="只补 tests/cases.yml，不修改 supported-versions.yml",
    )
    parser.add_argument(
        "--fallback-out",
        type=Path,
        help="渠道缺产物、无法登记版本的包写到这个 JSON，供回退新建 docker 镜像",
    )
    parser.add_argument(
        "--run-url",
        default=os.environ.get("RUN_URL", ""),
        help="本次 GitHub Actions 运行链接，写入 PR 正文",
    )
    args = parser.parse_args()

    if args.items_file:
        payload = Path(args.items_file).read_text(encoding="utf-8")
    else:
        payload = args.items
    items = json.loads(payload or "[]")
    if not isinstance(items, list) or not items:
        raise SystemExit("--items 需要非空 JSON 数组")

    return run(
        repo_dir=Path(args.repo),
        items=items,
        target_repo=args.target_repo,
        base_branch=args.base,
        fork_repo=args.fork_repo,
        token=_env("GITCODE_TOKEN"),
        dry_run=args.dry_run,
        cases_only=args.cases_only,
        fallback_out=args.fallback_out,
        run_url=args.run_url,
    )


if __name__ == "__main__":
    sys.exit(main())
