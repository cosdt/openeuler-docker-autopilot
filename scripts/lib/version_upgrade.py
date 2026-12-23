#!/usr/bin/env python3
"""应用版本升级的确定性落盘（场景二）。

Dockerfile 不再机械替换版本串：升级目标 Dockerfile 由 AI 结合看板证据包与上游
源码生成（见 ``scripts/harness/upgrade_apply.py``），本模块只做确定性的目录复制、
校验和元数据登记：

1. 复制该应用最新的 ``{old_version}/{os_version}/`` 目录为 ``{new_version}/{os_version}/``；
2. 用 AI 生成的完整 Dockerfile 覆盖新目录中的 Dockerfile，并做最小可用性校验；
3. 在应用根目录的 ``README.md`` / ``doc/image-info.yml`` 版本表里**追加**新版本行，
   旧版本行保留；
4. 往 ``meta.yml`` 追加 ``<new_version>-<oe_tag>: {path: ...}`` 条目。

Fail closed：生成内容为空、缺 ``FROM`` 或没有出现新版本号时直接报错并清理目录，
绝不产出半成品。
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from scripts.lib.task_spec import _os_tag


class UpgradeError(RuntimeError):
    """无法安全地完成升级落盘。"""


@dataclass(frozen=True)
class UpgradePlan:
    old_version: str
    os_version: str
    src_dir: Path


# README / image-info 是应用级文件（应用根目录），与版本目录同级。
# 两者都含版本表，升级时按「追加新行、保留旧行」处理。
_ROOT_VERSION_FILES = ("README.md", "doc/image-info.yml")

# 共享的应用级元数据文件只追加新版本行/条目；在目标仓 .gitattributes 中登记
# union 合并驱动后，多个 OS PR 分别合入时 Git 会自动保留双方的追加行，不会
# 因为同一插入位置产生冲突。目标仓已有 **/image-list.yml merge=union 的先例。
UNION_MERGE_RULES = (
    "**/README.md merge=union",
    "**/doc/image-info.yml merge=union",
    "**/meta.yml merge=union",
)


def ensure_union_merge_attributes(repo_dir: Path) -> Path | None:
    """确保目标仓根 .gitattributes 登记共享文件的 union 合并规则。

    返回被修改的 .gitattributes 路径；已经存在全部规则时返回 None。
    """

    path = repo_dir / ".gitattributes"
    existing_text = path.read_text(encoding="utf-8") if path.is_file() else ""
    existing = {line.strip() for line in existing_text.splitlines()}
    missing = [rule for rule in UNION_MERGE_RULES if rule not in existing]
    if not missing:
        return None
    text = existing_text
    if text and not text.endswith("\n"):
        text += "\n"
    text += "\n".join(missing) + "\n"
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def _version_key(name: str) -> tuple:
    key: list[tuple[int, int, str]] = []
    for part in re.split(r"[.-]", name):
        if part.isdigit():
            key.append((1, int(part), ""))
        else:
            key.append((0, 0, part.lower()))
    return tuple(key)


def _numeric_parts(name: str) -> tuple[int, ...] | None:
    """纯数字版本（1.18.2 / 2026.11.16）转成可比较的 key；否则返回 None。"""
    parts = [part for part in re.split(r"[.-]", str(name or "").strip().lstrip("vV")) if part]
    if not parts or not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def existing_version_dirs(app_dir: Path) -> list[str]:
    """应用根目录下已有版本目录的名字（只算含 ``*/Dockerfile`` 的目录）。"""

    return sorted(
        entry.name
        for entry in app_dir.iterdir()
        if entry.is_dir() and any(entry.glob("*/Dockerfile"))
    )


def normalize_os_name(app_dir: Path, value: str) -> str:
    """把 Issue / 输入的 openEuler 版本映射成仓库里的 os 目录名。

    仓库目录统一小写（``24.03-lts-sp4``），Issue 标题通常写 ``24.03-LTS-SP4``；
    已有同名目录时沿用其大小写，没有时退化为小写形式。
    """
    wanted = str(value or "").strip()
    if not wanted:
        return ""
    if app_dir.is_dir():
        for entry in app_dir.iterdir():
            if entry.is_dir() and entry.name.casefold() == wanted.casefold():
                return entry.name
    return wanted.lower()


def version_os_dockerfile(
    app_dir: Path, version: str, os_name: str
) -> Path | None:
    """``version`` 在指定 os 目录下的 Dockerfile；不存在时返回 None。"""
    target = str(version or "").strip().lstrip("vV").lower()
    wanted = str(os_name or "").strip().casefold()
    if not target or not wanted:
        return None
    for dockerfile in app_dir.glob("*/*/Dockerfile"):
        if (
            dockerfile.parts[-3].strip().lstrip("vV").lower() == target
            and dockerfile.parts[-2].casefold() == wanted
        ):
            return dockerfile
    return None


def rewrite_base_os(text: str, source_os: str, target_os: str) -> str:
    """把 ``openeuler/openeuler:<source_os>`` 基础镜像改成目标 OS。

    升级到另一条 openEuler 版本线时，复制源目录仍是原 OS 的版本目录；
    这里只确定性地改写官方基础镜像标签，其余内容交给 AI 生成与验证。
    """
    if (
        not text
        or not source_os
        or not target_os
        or source_os.casefold() == target_os.casefold()
    ):
        return text
    pattern = re.compile(
        rf"(openeuler/openeuler:){re.escape(source_os)}(?![\w.-])",
        re.IGNORECASE,
    )
    return pattern.sub(lambda match: f"{match.group(1)}{target_os}", text)


def plan_upgrade(
    app_dir: Path, target_version: str = "", target_os: str = ""
) -> UpgradePlan:
    """选取复制源：优先同一版本线上、低于目标版本的最高目录。

    一个应用目录里可能同时存在多条版本线（例如 parquet 的 1.18.x 与 2.x
    分别对应不同上游产品）。目标版本是纯数字时，不能直接复制目录里版本号
    更高的另一条线，否则 README / doc 会被错误改写；此时只在严格低于目标
    版本的目录里选最高者。没有可用候选时回退到原来的“最高版本”行为。

    ``target_os`` 是 Issue / 手动指定的目标 openEuler 版本：复制源仍取同一
    版本线，避免把 ``24.03-lts-sp4`` 这类「目录名就是 OS」的历史目录当成
    应用版本；目标目录的 os 段用 ``target_os``。
    """
    dockerfiles = list(app_dir.glob("*/*/Dockerfile"))
    if not dockerfiles:
        raise UpgradeError(f"{app_dir.name}: 没有 */*/Dockerfile，无法规划升级")

    target = _numeric_parts(target_version) if target_version else None
    if target is not None:
        candidates = [
            dockerfile
            for dockerfile in dockerfiles
            if (parts := _numeric_parts(dockerfile.parts[-3])) is not None
            and parts < target
        ]
        if candidates:
            dockerfiles = candidates

    best = max(
        dockerfiles,
        key=lambda dockerfile: (
            _version_key(dockerfile.parts[-3]),
            _version_key(dockerfile.parts[-2]),
        ),
    )
    os_version = (
        normalize_os_name(app_dir, target_os)
        if str(target_os or "").strip()
        else best.parts[-2]
    )
    return UpgradePlan(
        old_version=best.parts[-3],
        os_version=os_version,
        src_dir=best.parent,
    )


def plan_upgrade_for_os(
    app_dir: Path, target_version: str, target_os: str
) -> UpgradePlan:
    """为指定 openEuler 版本挑选复制源。

    与前台的 ``plan_upgrade`` 不同：这里先找**同 OS** 的历史版本目录，
    找不到时再退回任意 OS 的目录（允许用同一版本在另一 OS 的目录补出新 OS
    目录，也允许从更新的版本目录回退复制，因为下一步由 Agent 重写 Dockerfile）。
    """
    dockerfiles = list(app_dir.glob("*/*/Dockerfile"))
    if not dockerfiles:
        raise UpgradeError(f"{app_dir.name}: 没有 */*/Dockerfile，无法规划升级")
    wanted_os = normalize_os_name(app_dir, target_os)
    target = _numeric_parts(target_version)
    if target is not None:
        below = [
            dockerfile
            for dockerfile in dockerfiles
            if (parts := _numeric_parts(dockerfile.parts[-3])) is not None
            and parts < target
        ]
        if below:
            dockerfiles = below
    same_os = [
        dockerfile
        for dockerfile in dockerfiles
        if dockerfile.parts[-2].casefold() == wanted_os.casefold()
    ]
    pool = same_os or dockerfiles
    best = max(
        pool,
        key=lambda dockerfile: (
            _version_key(dockerfile.parts[-3]),
            _version_key(dockerfile.parts[-2]),
        ),
    )
    return UpgradePlan(
        old_version=best.parts[-3],
        os_version=wanted_os,
        src_dir=best.parent,
    )


def _version_pattern(version: str) -> re.Pattern[str]:
    # 整串匹配：左侧不能是字母/数字/点（避免 12.1.0 里的 2.1.0），
    # 右侧既不能接字母数字（避免 2.1.0rc1），也不能接 ".数字"（避免 2.1.0.1）。
    return re.compile(
        rf"(?<![\w.]){re.escape(version)}(?![\w])(?!\.\d)"
    )


def _os_tokens(old_os: str, new_os: str) -> list[tuple[str, str]]:
    """版本表里 OS 的三种写法：目录名、展示名、tag 后缀。"""
    if not old_os or not new_os or old_os.casefold() == new_os.casefold():
        return []
    pairs = {
        (old_os, new_os),
        (old_os.upper(), new_os.upper()),
        (_os_tag(old_os), _os_tag(new_os)),
    }
    return sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)


def _version_tokens(old_version: str, new_version: str) -> list[tuple[str, str]]:
    """同一版本在 tag 里可能写成 28_25 / 28+25 / 4.0.3 等形态。"""
    pairs = {(old_version, new_version)}
    for separator in (".", "+"):
        if separator in old_version:
            pairs.add(
                (
                    old_version.replace(separator, "_"),
                    new_version.replace(separator, "_"),
                )
            )
    return sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)


def _row_matches_os(line: str, os_version: str = "") -> bool:
    """判断版本表里的一行是否属于指定 openEuler 版本。"""

    wanted = str(os_version or "").strip().casefold()
    if not wanted:
        return True
    lowered = line.casefold()
    if f"/{wanted}/dockerfile" in lowered:
        return True
    return (
        re.search(rf"(?<![\w.-]){re.escape(wanted)}(?![\w-])", lowered)
        is not None
    )


def _append_version_row(
    text: str,
    old_version: str,
    new_version: str,
    old_os: str = "",
    new_os: str = "",
) -> tuple[str, bool]:
    """在 Markdown 版本表的旧版本行之后追加新版本行；旧行保留。

    只处理表格行（README / image-info 的版本表）；没有匹配表格时原样返回，
    避免对非表格内容做原地改写。``old_os`` / ``new_os`` 不同表示升级到另一条
    openEuler 版本线，复制出的新行会同时改写 OS 目录名、tag 后缀与展示名。
    """
    lines = text.splitlines(keepends=True)
    new_pattern = _version_pattern(new_version)
    if any(
        line.lstrip().startswith("|")
        and new_pattern.search(line)
        and _row_matches_os(line, new_os)
        for line in lines
    ):
        return text, False

    old_pattern = _version_pattern(old_version)
    for index, line in enumerate(lines):
        if not line.lstrip().startswith("|") or not old_pattern.search(line):
            continue
        if old_os and not _row_matches_os(line, old_os):
            continue
        updated = line
        for old_token, new_token in _version_tokens(old_version, new_version):
            updated = _version_pattern(old_token).sub(new_token, updated)
        for old_token, new_token in _os_tokens(old_os, new_os):
            updated = _version_pattern(old_token).sub(new_token, updated)
        if updated == line:
            continue
        if not updated.endswith(("\n", "\r")):
            updated += "\n"
        lines.insert(index + 1, updated)
        return "".join(lines), True
    return text, False


# openEuler 官方镜像的 [source] / [update-source] / [debuginfo] 仓库 repodata
# 长期 404（repomd.xml 引用的 primary/filelists/updateinfo 在 repo.openeuler.org、
# de-repo、dl-cdn 等节点均不存在）。仅清缓存不够：重新拉到的还是同一份坏元数据。
# 因此每个构建阶段在 FROM 后先清空 dnf/yum 缓存强制刷新，再把
# skip_if_unavailable=True 写进 dnf.conf，让 dnf 跳过不可用仓库继续安装。
_CACHE_CLEAN_MARKER = "# autopilot: refresh dnf metadata"
_CACHE_CLEAN_RUN = (
    f"{_CACHE_CLEAN_MARKER}\n"
    "RUN rm -rf /var/cache/dnf /var/cache/yum \\\n"
    "    && (dnf clean all 2>/dev/null || yum clean all 2>/dev/null || true) \\\n"
    "    && mkdir -p /etc/dnf \\\n"
    "    && (grep -qxF skip_if_unavailable=True /etc/dnf/dnf.conf 2>/dev/null \\\n"
    "        || echo skip_if_unavailable=True >> /etc/dnf/dnf.conf)"
)


def ensure_repo_cache_cleaned(text: str) -> str:
    """在每个构建阶段的 FROM 后注入清缓存 + 容忍不可用仓库的 RUN。

    openEuler 的 source/update-source 仓库 repodata 404 会让任意 ``dnf install``
    直接失败；这里先清空元数据缓存强制重拉，再写 ``skip_if_unavailable=True``。
    已注入过时原样返回，保证可重复调用；``FROM scratch`` 阶段没有 shell，跳过。
    """
    if not text or _CACHE_CLEAN_MARKER in text:
        return text
    out: list[str] = []
    for line in text.splitlines():
        out.append(line)
        match = re.match(
            r"(?i)^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", line
        )
        if match and match.group(1).lower() != "scratch":
            out.append(_CACHE_CLEAN_RUN)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


_SHORT_HASH_RE = re.compile(r"^[0-9a-fA-F]{7,11}$")


def _dockerfile_has_version(text: str, version: str) -> bool:
    # 版本来自上游 tag 时可能自带 v 前缀（如 Gradle 的 v9.9.3），而 Dockerfile
    # 的 ARG、下载路径、安装目录通常不带 v。统一剥掉再用可选的 v? 匹配，
    # 否则会拼成 vv?9.9.3，只认带 v 的写法。
    probe = version
    if len(version) > 1 and version[0] in {"v", "V"}:
        probe = version[1:]
    pattern = re.compile(
        rf"(?<![0-9A-Za-z])v?{re.escape(probe)}(?![0-9A-Za-z])",
        re.IGNORECASE,
    )
    if pattern.search(text) is not None:
        return True
    # 目录/tag 用 7 位短哈希时，Dockerfile 里应保留完整哈希（下载/检出的真实 ref）
    if _SHORT_HASH_RE.fullmatch(version):
        return re.search(
            rf"(?<![0-9a-fA-F]){re.escape(version)}[0-9a-fA-F]{{8,}}", text
        ) is not None
    return False


_HELPER_WRITE_RE = re.compile(
    r">\s*(?P<path>[\w./+-]+\.(?:py|sh|bash|pl|rb))\b"
)
_INLINE_ARM_RE = re.compile(
    r"aarch64|arm64|armv8|ldapr|rcpc|lse2|kunpeng", re.IGNORECASE
)


def _instructions(text: str) -> list[str]:
    """按续行符把 Dockerfile 拆成逻辑指令，用于定位单条 RUN 内的内联写入。"""
    instructions: list[str] = []
    buffer: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not buffer and (not line.strip() or line.lstrip().startswith("#")):
            continue
        buffer.append(line)
        if line.endswith("\\"):
            continue
        instructions.append("\n".join(buffer))
        buffer = []
    if buffer:
        instructions.append("\n".join(buffer))
    return instructions


def inline_arm_helper_writes(text: str) -> list[str]:
    """同一条 RUN 内写出、且内容与 ARM 相关的辅助脚本文件名。

    只看脚本内容所在的指令本身，避免把 ``TARGETARCH``/``arm64`` 这类架构映射
    误判成 ARM 源码修改；写 base64/gzip 等与架构无关的辅助脚本不受影响，
    服务运行配置（``/etc`` 下的脚本）也不算源码修改。
    """
    names: list[str] = []
    for instruction in _instructions(text or ""):
        if not instruction.lstrip().upper().startswith("RUN"):
            continue
        if not _INLINE_ARM_RE.search(instruction):
            continue
        for match in _HELPER_WRITE_RE.finditer(instruction):
            path = match.group("path")
            if path.startswith("/etc/"):
                continue
            name = path.rsplit("/", 1)[-1]
            if name not in names:
                names.append(name)
    return names


def check_dockerfile(
    text: str, new_version: str, aarch64_patch: str | None = None
) -> list[str]:
    """校验 AI 生成的 Dockerfile 和可选 ARM patch；返回可读问题列表。"""
    findings: list[str] = []
    stripped = (text or "").strip()
    if not stripped:
        findings.append("生成的 Dockerfile 为空")
        return findings
    if re.search(r"(?im)^\s*FROM\s+\S+", stripped) is None:
        findings.append("生成的 Dockerfile 缺少 FROM 指令")
    if not _dockerfile_has_version(stripped, new_version):
        findings.append(f"生成的 Dockerfile 没有出现目标版本 {new_version}")
    patch = (aarch64_patch or "").strip()
    if patch:
        if "diff --git " not in patch or "\n@@ " not in "\n" + patch:
            findings.append("aarch64_patch 不是有效的文本 unified diff")
        if "aarch64.patch" not in stripped:
            findings.append("返回 aarch64_patch 时 Dockerfile 必须 COPY 并应用 aarch64.patch")
    # 反向校验：ARM 适配的内联文件覆盖就是 upstream_arm 要求提取的形态。
    # 只做单向校验时，新版本从内联版本复制而来就会把已提取的 patch 退回内联。
    inline = inline_arm_helper_writes(stripped)
    if inline:
        names = "、".join(inline)
        if patch or "aarch64.patch" in stripped:
            findings.append(
                f"Dockerfile 已应用 aarch64.patch，但仍在 RUN 内联写入 {names}；"
                "必须删除内联修改，保证 ARM 修改只通过 aarch64.patch 应用一次"
            )
        else:
            findings.append(
                f"Dockerfile 在 RUN 内联写入 ARM 相关脚本 {names}；"
                "ARM 适配的内联覆盖必须提取到同目录 aarch64.patch，"
                "在 Dockerfile 里 COPY 并应用，并通过 aarch64_patch 返回该 diff"
            )
    return findings


def apply_upgrade(
    app_dir: Path,
    plan: UpgradePlan,
    new_version: str,
    dockerfile_text: str,
    *,
    supporting_files: dict[str, str] | None = None,
    aarch64_patch: str | None = None,
    match_version: str | None = None,
) -> list[Path]:
    """复制目录、写入 AI 生成的 Dockerfile/ARM patch、更新版本元数据。

    ``new_version`` 是目录与 tag 使用的版本名；``match_version`` 是 Dockerfile
    里应出现的真实版本（默认同 ``new_version``）。两者不同用于提交哈希作为
    版本号的场景：目录/tag 用 7 位短哈希，Dockerfile 保留完整哈希。
    ``supporting_files`` 是审计后需要改写的辅助文件（相对版本目录 -> 新内容），
    例如 ``build-QGIS.sh``；只在从旧版本目录复制出的新目录里落盘。
    """
    if (
        new_version == plan.old_version
        and plan.src_dir.name.casefold() == plan.os_version.casefold()
    ):
        raise UpgradeError(f"{app_dir.name}: 目标版本与当前版本相同（{new_version}）")

    findings = check_dockerfile(
        dockerfile_text, match_version or new_version, aarch64_patch
    )
    if findings:
        raise UpgradeError(f"{app_dir.name}: " + "；".join(findings))

    dockerfile_text = rewrite_base_os(
        dockerfile_text, plan.src_dir.name, plan.os_version
    )
    dockerfile_text = ensure_repo_cache_cleaned(dockerfile_text)

    dst_dir = app_dir / new_version / plan.os_version
    if dst_dir.exists():
        raise UpgradeError(f"{app_dir.name}: 目标目录已存在 {dst_dir.relative_to(app_dir)}")

    shutil.copytree(plan.src_dir, dst_dir)

    meta = app_dir / "meta.yml"
    if not meta.is_file():
        shutil.rmtree(dst_dir, ignore_errors=True)
        raise UpgradeError(f"{app_dir.name}: 缺少 meta.yml，无法登记新版本")

    changed: list[Path] = []
    originals: dict[Path, str] = {}

    def _rewrite(path: Path, text: str) -> None:
        originals.setdefault(path, path.read_text(encoding="utf-8"))
        path.write_text(text, encoding="utf-8")
        changed.append(path)

    try:
        dockerfile = dst_dir / "Dockerfile"
        dockerfile.write_text(dockerfile_text.rstrip() + "\n", encoding="utf-8")
        changed.append(dockerfile)

        if (aarch64_patch or "").strip():
            patch = dst_dir / "aarch64.patch"
            patch.write_text(aarch64_patch.rstrip() + "\n", encoding="utf-8")
            changed.append(patch)

        for rel, content in sorted((supporting_files or {}).items()):
            target = (dst_dir / rel).resolve()
            if dst_dir.resolve() not in target.parents:
                raise UpgradeError(f"{app_dir.name}: 辅助文件路径非法 {rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            changed.append(target)

        # 应用级文件：README / doc/image-info.yml 位于应用根目录，追加新版本行
        for rel in _ROOT_VERSION_FILES:
            path = app_dir / rel
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            updated, appended = _append_version_row(
                text,
                plan.old_version,
                new_version,
                old_os=plan.src_dir.name,
                new_os=plan.os_version,
            )
            if not appended:
                # 复制源的目录名不一定出现在版本表里：scann 这类应用的目录是
                # 短哈希（78dddb1/cf993d2），plan 却按「最高纯数字目录」选到
                # 1.4.2，版本表里根本没有 1.4.2 这一行，逐字替换自然无处可改。
                # 退回到版本表里真实存在、且与目标最接近的版本行做模板。
                for anchor, anchor_os in _version_row_anchors(app_dir, plan):
                    updated, appended = _append_version_row(
                        text,
                        anchor,
                        new_version,
                        old_os=anchor_os,
                        new_os=plan.os_version,
                    )
                    if appended:
                        break
            if appended:
                _rewrite(path, updated)

        # doc/image-info.yml 存在就必须把新 tag 写进版本表：它是镜像的公开登记，
        # 漏掉会出现「PR 正文声称已登记、实际没有」的静默缺陷。找不到可复制的
        # 模板行时 fail closed，让分支不推送而不是产出缺登记的 PR。
        info_path = app_dir / "doc" / "image-info.yml"
        if info_path.is_file() and not _has_os_version_row(
            info_path.read_text(encoding="utf-8"),
            new_version,
            plan.os_version,
        ):
            raise UpgradeError(
                f"{app_dir.name}: doc/image-info.yml 存在但版本表里没有 "
                f"{new_version}（{plan.os_version}）这一行，找不到可复制的模板行"
            )

        entry = _meta_entry_text(
            meta.read_text(encoding="utf-8"), new_version, plan.os_version
        )
        if entry is not None:
            _rewrite(meta, entry)
    except Exception:
        shutil.rmtree(dst_dir, ignore_errors=True)
        for path, text in originals.items():
            path.write_text(text, encoding="utf-8")
        raise
    return changed


def _meta_entry_text(text: str, new_version: str, os_version: str) -> str | None:
    """返回追加新条目后的 meta.yml 内容；条目已存在时返回 None。"""
    key = f"{new_version}-{_os_tag(os_version)}"
    if re.search(rf"^{re.escape(key)}\s*:", text, re.MULTILINE):
        return None
    entry = f"{key}:\n  path: {new_version}/{os_version}/Dockerfile\n"
    if text and not text.endswith("\n"):
        text += "\n"
    return text + entry


def _has_version_row(text: str, version: str) -> bool:
    pattern = _version_pattern(version)
    return any(
        line.lstrip().startswith("|") and pattern.search(line)
        for line in text.splitlines()
    )


def _has_os_version_row(text: str, version: str, os_version: str) -> bool:
    pattern = _version_pattern(version)
    return any(
        line.lstrip().startswith("|")
        and pattern.search(line)
        and _row_matches_os(line, os_version)
        for line in text.splitlines()
    )


def _version_row_anchors(
    app_dir: Path, plan: UpgradePlan
) -> list[tuple[str, str]]:
    """版本表里真实存在的版本行，按「与目标版本接近程度」排序。

    ``plan.old_version`` 取自目录名，但目录名未必出现在 README / image-info
    的版本表里（例如 scann 的目录是提交短哈希，plan 却选到了纯数字的
    ``1.4.2``）。此时需要拿表里实际存在的行当模板：优先同一 OS、数字版本、
    版本号最高的目录，最后才回退到任意目录。
    """
    version_dirs = [
        name for name in existing_version_dirs(app_dir) if name != plan.old_version
    ]
    same_os: list[tuple[str, str]] = []
    other_os: list[tuple[str, str]] = []
    for name in version_dirs:
        for os_dir in sorted((app_dir / name).glob("*/Dockerfile")):
            os_name = os_dir.parent.name
            entry = (name, os_name)
            if os_name.casefold() == plan.os_version.casefold():
                same_os.append(entry)
            else:
                other_os.append(entry)

    def _rank(item: tuple[str, str]) -> tuple:
        version, os_name = item
        numeric = _numeric_parts(version)
        return (
            1 if numeric is not None else 0,
            _version_key(version),
            _version_key(os_name),
        )

    return sorted(same_os, key=_rank, reverse=True) + sorted(
        other_os, key=_rank, reverse=True
    )


def ensure_version_registered(
    app_dir: Path, version: str, os_version: str
) -> list[Path]:
    """补齐版本的确定性登记：``meta.yml`` 与 README / image-info 版本表。

    审计修复可能只改 Dockerfile，而 CI 以 ``meta.yml`` 决定构建哪个目录；
    版本标签表（README、doc/image-info.yml）也可能落后。这里只做「缺什么补
    什么」：meta 缺条目就追加；版本表缺该版本行时，复制现有版本行并替换版本
    串。已有内容一律保持原样，不删除旧版本。
    """
    changed: list[Path] = []

    meta = app_dir / "meta.yml"
    if meta.is_file():
        updated = _meta_entry_text(
            meta.read_text(encoding="utf-8"), version, os_version
        )
        if updated is not None:
            meta.write_text(updated, encoding="utf-8")
            changed.append(meta)

    others = [
        name for name in existing_version_dirs(app_dir) if name != version
    ]
    for rel in _ROOT_VERSION_FILES:
        path = app_dir / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if _has_version_row(text, version):
            continue
        for old_version in others:
            updated, appended = _append_version_row(text, old_version, version)
            if appended:
                path.write_text(updated, encoding="utf-8")
                changed.append(path)
                break
    return changed


def _version_os_anchors(
    app_dir: Path, *, exclude_version: str = "", exclude_os: str = ""
) -> list[tuple[str, str]]:
    """返回版本表可用的 (version, os) 模板锚点，优先同版本其他 OS 行。"""

    anchors: list[tuple[str, str]] = []
    for name in existing_version_dirs(app_dir):
        for dockerfile in sorted((app_dir / name).glob("*/Dockerfile")):
            os_name = dockerfile.parent.name
            if (
                name.casefold() == exclude_version.casefold()
                and os_name.casefold() == exclude_os.casefold()
            ):
                continue
            anchors.append((name, os_name))
    anchors.sort(
        key=lambda item: (
            item[0].casefold() == exclude_version.casefold(),
            _version_key(item[0]),
            _version_key(item[1]),
        ),
        reverse=True,
    )
    return anchors


def register_version_for_os(
    app_dir: Path, version: str, os_version: str
) -> list[Path]:
    """在已有目标版本目录的前提下，补齐指定 (version, os) 的元数据登记。

    用于把 PR 分支重放到最新 master 后重建版本行：同版本的其他 OS 行可以
    复用为模板，但不会把 ``version`` 在另一 OS 下的已有行误判为已登记。
    """

    changed: list[Path] = []
    meta = app_dir / "meta.yml"
    if not meta.is_file():
        raise UpgradeError(f"{app_dir.name}: 缺少 meta.yml，无法登记版本")
    updated = _meta_entry_text(
        meta.read_text(encoding="utf-8"), version, os_version
    )
    if updated is not None:
        meta.write_text(updated, encoding="utf-8")
        changed.append(meta)

    anchors = _version_os_anchors(
        app_dir, exclude_version=version, exclude_os=os_version
    )
    for rel in _ROOT_VERSION_FILES:
        path = app_dir / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if _has_os_version_row(text, version, os_version):
            continue
        appended_any = False
        for anchor_version, anchor_os in anchors:
            updated_text, appended = _append_version_row(
                text,
                anchor_version,
                version,
                old_os=anchor_os,
                new_os=os_version,
            )
            if appended:
                path.write_text(updated_text, encoding="utf-8")
                changed.append(path)
                appended_any = True
                break
        if rel == "doc/image-info.yml" and not appended_any:
            if not _has_os_version_row(
                path.read_text(encoding="utf-8"), version, os_version
            ):
                raise UpgradeError(
                    f"{app_dir.name}: doc/image-info.yml 存在但版本表里没有 "
                    f"{version}（{os_version}）这一行，找不到可复制的模板行"
                )
    return changed
