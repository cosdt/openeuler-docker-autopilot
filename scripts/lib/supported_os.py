#!/usr/bin/env python3
"""长期支持 openEuler 版本列表的读取与规范化（场景二）。

列表维护在 ``config/supported-os.yml``；标题里的 OS 是必须升级的目标，
其余列表里的版本在主目标验证通过后尝试生成与验证。
"""

from __future__ import annotations

from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SUPPORTED_OS_FILE = PROJECT_ROOT / "config" / "supported-os.yml"


class SupportedOsError(ValueError):
    """支持 OS 配置格式错误。"""


def normalize_os_version(value: object) -> str:
    """统一成仓库目录/分支 tag 使用的小写形式。"""

    return str(value or "").strip().lower()


def load_supported_os(path: str | Path | None = None) -> list[str]:
    """读取支持 OS 列表，保持配置顺序并去重。"""

    config_path = Path(path) if path is not None else DEFAULT_SUPPORTED_OS_FILE
    if not config_path.is_file():
        raise SupportedOsError(f"supported OS file not found: {config_path}")
    try:
        payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        raise SupportedOsError(
            f"cannot read supported OS file {config_path}: {error}"
        ) from error
    if isinstance(payload, dict):
        entries = payload.get("supported_os")
    else:
        entries = payload
    if not isinstance(entries, list) or not entries:
        raise SupportedOsError(
            f"{config_path}: supported_os must be a non-empty list"
        )
    result: list[str] = []
    seen: set[str] = set()
    for raw in entries:
        value = normalize_os_version(raw)
        if not value:
            raise SupportedOsError(f"{config_path}: supported_os contains empty value")
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def other_supported_os(
    primary_os: object,
    path: str | Path | None = None,
) -> list[str]:
    """返回标题 OS 之外、等待尝试生成的支持 OS 列表。"""

    primary = normalize_os_version(primary_os)
    return [
        value
        for value in load_supported_os(path)
        if value.casefold() != primary.casefold()
    ]
