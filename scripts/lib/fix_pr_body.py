#!/usr/bin/env python3
"""
生成 Fix PR 的标题和正文，供 workflow 的 Create fix PR 步骤调用。

从 ci-data 分支读取分析报告和修复摘要，输出 JSON：
  {"title": "...", "body": "..."}
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
from scripts.lib import ci_data


def extract_section(text: str, heading: str) -> str:
    lines, capturing, result = text.splitlines(), False, []
    for line in lines:
        if re.match(r'#+\s*' + re.escape(heading), line):
            capturing = True
            continue
        if capturing:
            if line.startswith('#'):
                break
            result.append(line)
    return '\n'.join(result).strip()


def extract_field(text: str, field: str) -> str:
    for line in text.splitlines():
        if field in line and ':' in line:
            v = line.split(':', 1)[-1].strip().lstrip('*').strip()
            if v:
                return v
    return ''


def _changed_files_from_env() -> list[str]:
    raw = os.environ.get("FIX_CHANGED_FILES", "")
    return [line.strip() for line in raw.splitlines() if line.strip()]


def build(
    pr_num: int, pr_title: str, changed_files: list[str] | None = None
) -> dict:
    analysis    = ci_data.read_file(ci_data.analysis_path(pr_num)) or ''
    fix_summary = ci_data.read_file(ci_data.fix_summary_path(pr_num)) or ''

    root_cause = extract_section(analysis, '根因定位') or extract_section(analysis, '直接错误')
    fix_desc   = extract_section(fix_summary, '修复逻辑') or extract_section(fix_summary, '修复的问题')
    fix_files  = extract_section(fix_summary, '修改的文件')
    fail_type  = extract_field(analysis, '失败类型')

    m = re.search(r'】(.+?)(?:容器镜像)?升级至([\d][\w.\-]+?)(?=版本|$|\s)', pr_title)
    if not m:
        m = re.search(
            r'】\s*(?:\[kunpeng-install:(?:source|binary)\]\s*)?'
            r'(?:add|upgrade)\s+(\S+)\s+([\d][\w.\-]+)',
            pr_title,
        )
    if m:
        title = f"fix: {m.group(1).strip()} {m.group(2).strip()} (fix #{pr_num})"
    else:
        title = f"fix: {pr_title} (fix #{pr_num})"
    fail_type_labels = {
        "build-error": "构建失败",
        "runtime-error": "功能测试失败",
        "os-identity": "系统版本校验失败",
        "infra": "基础设施故障",
        "hard-stop": "门禁阻断",
        "workspace-hygiene": "工作区污染",
        "candidate-scope": "变更超出任务范围",
        "image-contract": "镜像契约问题",
        "test-contract": "测试契约问题",
        "lint-advisory": "规范检查告警",
        "unclassified": "未分类",
    }
    if changed_files is None:
        changed_files = _changed_files_from_env()
    actual_files = list(
        dict.fromkeys(str(path).strip() for path in changed_files if str(path).strip())
    )
    files_text = (
        "\n".join(f"- `{path}`" for path in actual_files)
        if actual_files
        else (fix_files or '（详见本次提交的 diff）')
    )
    fail_type_text = (
        f"{fail_type_labels[fail_type]}（`{fail_type}`）"
        if fail_type in fail_type_labels
        else f"`{fail_type or '未知'}`"
    )
    body  = f"""## 修复 PR #{pr_num}

**根因**：
{root_cause or '（详见 CI 分析报告）'}

**修复内容**：
{fix_desc or '（详见修复摘要）'}

**修改的文件**：
{files_text}

---
- 失败类型：{fail_type_text}
- 原始 PR：#{pr_num} — {pr_title}
- 🤖 由自动修复流程生成"""

    return {'title': title, 'body': body}


if __name__ == '__main__':
    pr_num   = int(os.environ['PR_NUMBER'])
    pr_title = os.environ['PR_TITLE']
    print(json.dumps(build(pr_num, pr_title), ensure_ascii=False))
