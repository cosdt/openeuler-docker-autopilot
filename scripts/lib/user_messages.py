"""把内部校验错误与规划失败原因转成面向 Issue 读者的中文说明。"""

from __future__ import annotations

import re

_EXACT_REASONS = {
    "automatic latest release lookup requires a GitHub repository URL": (
        "自动查询最新版本需要 GitHub 仓库地址"
    ),
    "GitHub latest tag lookup returned an error": "GitHub 最新 tag 查询返回错误",
    "GitHub latest tag lookup returned invalid data": "GitHub 最新 tag 查询返回了无效数据",
    "GitHub repository has no release or tag": "GitHub 仓库没有可用的 Release 或 tag",
    "software.repo_url must be an HTTPS URL": "源码仓库地址必须是 HTTPS URL",
    "title package or version is ambiguous": "标题中的软件名或版本无法唯一确定",
    "package in title and body must match": "标题与正文中的软件名必须一致",
    "package in title and body must match (software.name must match the app in the title)": (
        "标题与正文中的软件名必须一致（标题里的应用名需与 software.name 相同）"
    ),
    "software.version must match the version in the title": (
        "正文中的软件版本必须与标题中的版本一致"
    ),
    "software.name must match the app in the title": (
        "正文中的软件名必须与标题中的应用名一致"
    ),
    "body must contain the upstream evidence JSON object": (
        "正文缺少上游证据字段，请按 Issue 指南填写（两列表格或平铺字段均可）"
    ),
    "install_candidates must be a list": "安装候选（install_candidates）必须是列表",
    "oe_version: unsupported openEuler version format": "openEuler 版本格式不受支持",
    "scope: expected all or a domain list": "Scope 需填写 all 或领域列表",
    "scope: all cannot be combined with domains": "Scope 不能把 all 与具体领域混用",
    "body: Target openEuler Version is required": (
        "正文必须填写 openEuler 目标版本（Target openEuler Version）"
    ),
    "title and body openEuler versions do not match": "标题与正文中的 openEuler 版本不一致",
    "duplicate Target openEuler Version field": "正文中重复填写了 openEuler 目标版本",
    "duplicate Scope field": "正文中重复填写了 Scope",
    "mode: expected plan or deliver": "内部模式参数不合法",
    "base_sha: expected a 40 character commit SHA": "内部基线提交格式不合法",
    "schema_version/scenario: unsupported request": "内部请求格式不受支持",
    "tracking_issue_number: invalid": "Issue 编号不合法",
    "request_key: does not match request contents": "内部请求指纹不匹配",
    "UpgradeRequest JSON must be an object": "内部请求记录格式不合法",
    "app is required": "缺少应用名",
    "version is required": "缺少版本号",
    "os_version is required": "缺少 openEuler 版本",
    "issue_number must be positive": "Issue 编号必须为正整数",
}

_PATTERN_REASONS = (
    (
        re.compile(r"^title must match\s*(?P<rest>.*)$", re.S),
        "标题格式不符合要求，请按 Issue 提交指南中的模板填写标题。",
    ),
    (
        re.compile(r"^missing required fields?:\s*(?P<fields>.+)$"),
        "缺少必填字段：{fields}",
    ),
    (
        re.compile(r"^invalid app name(?: in title)?:\s*(?P<name>.+)$"),
        "应用名不合法：{name}（只能包含字母、数字、点、下划线和连字符，且以字母或数字开头）",
    ),
    (
        re.compile(r"^invalid version(?: in title)?:\s*(?P<version>.+)$"),
        "版本号不合法：{version}",
    ),
    (
        re.compile(r"^unsupported openEuler version:\s*(?P<version>.+)$"),
        "不支持的 openEuler 版本：{version}",
    ),
    (
        re.compile(r"^scope: unsupported domain\s+(?P<domain>.+)$"),
        "Scope 包含不支持的领域：{domain}",
    ),
    (
        re.compile(r"^unsupported intent:\s*(?P<intent>.+)$"),
        "暂不支持的需求类型：{intent}",
    ),
    (
        re.compile(r"^(?P<field>[A-Za-z0-9_]+)\.(?P<key>[A-Za-z0-9_]+) is required$"),
        "缺少必填项：{field}.{key}",
    ),
    (
        re.compile(r"^(?P<field>[A-Za-z0-9_]+) must be a JSON object$"),
        "{field} 必须是 JSON 对象",
    ),
    (
        re.compile(r"^(?P<field>.+?) must be a list$"),
        "{field} 必须是列表",
    ),
    (
        re.compile(r"^(?P<field>.+?)\.type must be source or binary$"),
        "{field}.type 只能是 source 或 binary",
    ),
    (
        re.compile(r"^(?P<field>.+?)\.url must be an HTTPS URL$"),
        "{field}.url 必须是 HTTPS URL",
    ),
)

_PLANNING_REASONS = {
    "meta entry has no path": "meta.yml 条目缺少 path",
    "absolute meta path rejected": "meta.yml 中的 path 不能是绝对路径",
    "non-normalized meta path rejected": "meta.yml 中的 path 格式未规范化",
    "repository-relative meta path rejected": "meta.yml 中的 path 不能以仓库根目录相对路径形式书写",
    "meta path must match <app-version>/<oe-version>/Dockerfile": (
        "meta.yml 中的 path 必须符合 <应用版本>/<openEuler 版本>/Dockerfile 格式"
    ),
    "meta tag has unsupported openEuler suffix": "meta.yml 的 tag 使用了不支持的 openEuler 后缀",
    "tag application version does not match meta path": "tag 中的应用版本与 meta.yml 路径不一致",
    "meta path has unsupported openEuler version": "meta.yml 路径使用了不支持的 openEuler 版本",
    "tag openEuler version does not match meta path": "tag 中的 openEuler 版本与 meta.yml 路径不一致",
    "Dockerfile is missing from the fixed Git tree": "固定提交中缺少对应的 Dockerfile",
    "meta architecture is unsupported": "meta.yml 中声明了不支持的架构",
    "meta.yml is not indexed by image-list.yml": "image-list.yml 未收录该应用的 meta.yml",
}


_FIELD_NAMES = {
    "app": "应用名",
    "version": "版本号",
    "os_version": "openEuler 版本",
    "domain": "领域",
    "source_url": "源码仓库",
    "scope": "升级范围",
    "package_name": "软件名",
}


def _translate_fields(text: str) -> str:
    return ", ".join(
        _FIELD_NAMES.get(part.strip(), part.strip())
        for part in text.split(",")
        if part.strip()
    )


def humanize_rejection_reason(reason: object) -> str:
    """把内部异常文本转换成可读中文；无法识别时保留原文。"""

    raw = " ".join(str(reason or "").split())
    if not raw:
        return "未提供具体原因"
    exact = _EXACT_REASONS.get(raw)
    if exact:
        return exact
    for pattern, template in _PATTERN_REASONS:
        match = pattern.fullmatch(raw)
        if match is None:
            continue
        groups = {
            key: value.strip().strip("'\"")
            for key, value in match.groupdict().items()
            if value is not None
        }
        if "fields" in groups:
            groups["fields"] = _translate_fields(groups["fields"])
        return template.format(**groups) if groups else template
    return raw


def humanize_planning_reason(reason: object) -> str:
    raw = " ".join(str(reason or "").split())
    if not raw:
        return "未提供具体原因"
    return _PLANNING_REASONS.get(raw, raw)
