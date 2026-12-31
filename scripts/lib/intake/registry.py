"""Read-only registry and normalization helpers for Issue intake."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_APPS_FILE = PROJECT_ROOT / "config" / "upgrade-apps.yml"

UPGRADE_DOMAINS = (
    "AI",
    "Bigdata",
    "Cloud",
    "Database",
    "Distroless",
    "HPC",
    "Others",
    "Storage",
)
# Distroless 只维护基础/运行时镜像，不参与场景三的存量应用 openEuler 版本升级。
OE_UPGRADE_DOMAINS = tuple(
    domain for domain in UPGRADE_DOMAINS if domain != "Distroless"
)

_DOMAIN_ALIASES = {
    "ai": "AI",
    "人工智能": "AI",
    "机器学习": "AI",
    "ml": "AI",
    "bigdata": "Bigdata",
    "big data": "Bigdata",
    "大数据": "Bigdata",
    "cloud": "Cloud",
    "云计算": "Cloud",
    "云原生": "Cloud",
    "cloudnative": "Cloud",
    "virtualization": "Cloud",
    "虚拟化": "Cloud",
    "network": "Cloud",
    "网络": "Cloud",
    "database": "Database",
    "db": "Database",
    "数据库": "Database",
    "distroless": "Distroless",
    "hpc": "HPC",
    "高性能计算": "HPC",
    "others": "Others",
    "other": "Others",
    "其他": "Others",
    "storage": "Storage",
    "存储": "Storage",
}

_OS_VERSION_RE = re.compile(r"^\d{2}\.\d{2}(?:-lts)?(?:-sp\d+)?$", re.IGNORECASE)
_OS_LOOSE_RE = re.compile(
    r"(?:openEuler\s*)?(?P<major>\d{2})[.\s]+(?P<minor>\d{2})"
    r"(?:[\s_-]*lts)?(?:[\s_-]*sp\s*(?P<sp>\d+))?",
    re.IGNORECASE,
)


def normalize_domain(value: object) -> str:
    """Map a domain alias to the canonical target repository directory."""

    text = str(value or "").strip()
    if not text:
        return ""
    mapped = _DOMAIN_ALIASES.get(text.lower())
    if mapped:
        return mapped
    for domain in UPGRADE_DOMAINS:
        if domain.lower() == text.lower():
            return domain
    return ""


def normalize_os_version(value: object) -> str:
    """Normalize common natural-language openEuler version spellings."""

    text = " ".join(str(value or "").strip().split())
    if not text:
        return ""
    compact = (
        text.lower()
        .replace("openEuler", "")
        .strip()
        .replace(" ", "-")
        .replace("_", "-")
    )
    compact = re.sub(r"-{2,}", "-", compact)
    if _OS_VERSION_RE.fullmatch(compact):
        return compact.lower()
    match = _OS_LOOSE_RE.search(text)
    if match is None:
        return ""
    major = match.group("major")
    minor = match.group("minor")
    result = f"{major}.{minor}"
    if "lts" in text.lower():
        result += "-lts"
    if match.group("sp"):
        result += f"-sp{int(match.group('sp'))}"
    return result


@dataclass(frozen=True)
class AppEntry:
    name: str
    docker_app: str = ""
    conda_package: str = ""
    domain: str = ""
    source_url: str = ""
    aliases: tuple[str, ...] = ()

    @property
    def canonical_app(self) -> str:
        return (self.docker_app or self.name).strip().lower()

    @property
    def has_docker(self) -> bool:
        return bool(self.docker_app)

    @property
    def has_conda(self) -> bool:
        return bool(self.conda_package)


@dataclass(frozen=True)
class RegistrySnapshot:
    apps: Mapping[str, AppEntry] = field(default_factory=dict)
    aliases: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, apps_file: Path | str | None = None) -> "RegistrySnapshot":
        path = Path(
            apps_file
            or os.environ.get("INTAKE_APPS_FILE", "")
            or DEFAULT_APPS_FILE
        )
        if not path.is_file():
            return cls()
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        entries = raw.get("apps") if isinstance(raw, Mapping) else None
        if not isinstance(entries, list):
            return cls()
        apps: dict[str, AppEntry] = {}
        aliases: dict[str, str] = {}
        for item in entries:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            docker = item.get("docker") if isinstance(item.get("docker"), Mapping) else {}
            conda = item.get("conda") if isinstance(item.get("conda"), Mapping) else {}
            create = item.get("create") if isinstance(item.get("create"), Mapping) else {}
            aliases_raw = item.get("aliases") or []
            if isinstance(aliases_raw, str):
                aliases_raw = [aliases_raw]
            alias_values = tuple(
                str(alias).strip().lower()
                for alias in aliases_raw
                if str(alias).strip()
            )
            entry = AppEntry(
                name=name,
                docker_app=str(docker.get("app") or "").strip(),
                conda_package=str(conda.get("package") or "").strip(),
                domain=str(
                    docker.get("domain")
                    or create.get("domain")
                    or ""
                ).strip(),
                source_url=str(item.get("source_url") or "").strip(),
                aliases=alias_values,
            )
            apps[name.lower()] = entry
            if entry.canonical_app:
                apps.setdefault(entry.canonical_app, entry)
            if entry.conda_package:
                apps.setdefault(entry.conda_package.lower(), entry)
            for alias in alias_values:
                aliases[alias] = entry.canonical_app
        return cls(apps=apps, aliases=aliases)

    def resolve_app(self, name: object) -> AppEntry | None:
        text = str(name or "").strip().lower()
        if not text:
            return None
        alias = self.aliases.get(text)
        if alias and alias in self.apps:
            return self.apps[alias]
        return self.apps.get(text)


class DomainRegistry:
    """Small facade over canonical domain names."""

    @staticmethod
    def normalize(value: object) -> str:
        return normalize_domain(value)

    @staticmethod
    def domains() -> tuple[str, ...]:
        return UPGRADE_DOMAINS
