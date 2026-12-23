"""Map a GitCode Issue title to its scenario.

场景标题统一前缀后，用紧随其后的关键字区分：

* 场景一（新增镜像）：
  ``【自动升级需求】add <app> <version> docker image on openEuler <os>``
  或 ``【新建镜像需求】add <app> to <version> on openEuler <os>``
* 场景二（应用升级）：``【自动升级需求】upgrade <app> to <version> on openEuler <os>``
* 场景三（openEuler 升级）：``【自动升级需求】upgrade openEuler to <version>``

旧标题 ``【new-image】`` / ``【new-version】`` / ``【oe-upgrade】`` 不再支持。
"""

from __future__ import annotations

import re

SCENARIO_NEW_IMAGE = "new-image"
SCENARIO_UPGRADE = "upgrade-version"
SCENARIO_OE_UPGRADE = "oe-upgrade"

AUTO_UPGRADE_TITLE_PREFIX = "【自动升级需求】"
NEW_IMAGE_TITLE_PREFIX = "【新建镜像需求】"
NEW_IMAGE_ALT_TITLE_PREFIX = "【新增镜像需求】"
ISSUE_TITLE_PREFIXES = (
    AUTO_UPGRADE_TITLE_PREFIX,
    NEW_IMAGE_TITLE_PREFIX,
    NEW_IMAGE_ALT_TITLE_PREFIX,
)

# 「upgrade openEuler to <版本>」必须先于通用的应用升级标题匹配，否则会被当成
# `upgrade <app> to <version>`。
_OE_UPGRADE_TITLE_RE = re.compile(
    r"^\s*【自动升级需求】\s*upgrade\s+openEuler\s+to\s+\S+\s*$",
    re.IGNORECASE,
)
# app 可能是清单里的展示名（如 ``.NET Core`` / ``Spring Boot``），允许空格。
_UPGRADE_TITLE_RE = re.compile(
    r"^\s*【自动升级需求】\s*upgrade\s+.+?(?:\s+to\s+\S+)?\s+"
    r"on\s+openEuler(?:\s+\S+)?\s*$",
    re.IGNORECASE,
)
_NEW_IMAGE_TITLE_RE = re.compile(
    r"^\s*【自动升级需求】\s*add\s+.+?\s+docker\s+image\s+"
    r"on\s+openEuler(?:\s+\S+)?\s*$",
    re.IGNORECASE,
)
_NEW_IMAGE_ADD_TITLE_RE = re.compile(
    r"^\s*【(?:新建|新增)镜像需求】\s*add\s+.+?(?:\s+to\s+\S+)?\s+"
    r"on\s+openEuler(?:\s+\S+)?\s*$",
    re.IGNORECASE,
)


class IssueRoutingError(ValueError):
    """Raised when an Issue title does not name exactly one scenario."""


def route_issue(title: str) -> str:
    """Return the scenario encoded in the Issue title."""

    stripped = title.strip()
    if _OE_UPGRADE_TITLE_RE.fullmatch(stripped):
        return SCENARIO_OE_UPGRADE
    if _UPGRADE_TITLE_RE.fullmatch(stripped):
        return SCENARIO_UPGRADE
    if _NEW_IMAGE_TITLE_RE.fullmatch(stripped) or _NEW_IMAGE_ADD_TITLE_RE.fullmatch(
        stripped
    ):
        return SCENARIO_NEW_IMAGE
    raise IssueRoutingError(
        "无法判断场景：标题必须以 "
        "`【自动升级需求】add <app> <version> docker image on openEuler <version>`、"
        "`【新建镜像需求】add <app> to <version> on openEuler <version>`、"
        "`【自动升级需求】upgrade <app> to <version> on openEuler <version>` 或 "
        "`【自动升级需求】upgrade openEuler to <version>` 开头"
    )
