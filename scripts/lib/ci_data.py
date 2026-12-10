#!/usr/bin/env python3
"""
ci-data 分支读写工具

存储结构：
  ci-fix-log 分支（per-PR 记录）：
    ci-fix-log/{pr_number}/ci-analysis.md       — CI 失败分析报告
    ci-fix-log/{pr_number}/code-fix-summary.md  — 修复摘要
    ci-fix-log/{pr_number}/fix-notified         — 已通知标记

  main 分支（共享知识库）：
    failure-patterns/ci-failure-patterns.md  — 失败模式知识库（独立知识库仓）
"""

import os
import re
import sys
import time
import base64
import requests
from datetime import datetime

GITHUB_API   = "https://api.github.com"
CI_FIX_BRANCH = "ci-fix-log"
MAIN_BRANCH   = "main"


def _repo() -> str:
    return os.environ.get('GITHUB_REPOSITORY', 'cosdt/openeuler-docker-autopilot')


def _token() -> str:
    return os.environ.get('DISPATCH_TOKEN') or os.environ.get('GITHUB_TOKEN', '')


def _headers() -> dict:
    return {
        'Authorization': f'token {_token()}',
        'Accept': 'application/vnd.github.v3+json',
    }


def _retry(fn, attempts: int = 4, base_delay: float = 1.5, label: str = ''):
    """对 Contents API 调用做有限重试（传输层异常与 5xx）。

    **Why:** Contents API 偶发 500/502。2026-09-30 的 build-fix-amd64 就因为在写
    `dockerfile-target` 时吃到一次 500 而没有重试，整个阶段直接失败、链路中断——
    一次瞬时抖动不该有这种杀伤力。4xx 不重试（409 sha 冲突、401 权限这类重试无用）。
    """
    last = None
    for i in range(attempts):
        try:
            resp = fn()
        except requests.RequestException as e:
            last = e
        else:
            if resp.status_code < 500:
                return resp
            last = requests.HTTPError(f'HTTP {resp.status_code} from {resp.url}', response=resp)
        if i < attempts - 1:
            time.sleep(base_delay * (2 ** i))
    raise last


def ensure_branch(branch: str) -> None:
    """数据分支不存在时从 main 创建（ci-fix-log / testgen-log 通用）。"""
    url = f"{GITHUB_API}/repos/{_repo()}/git/refs/heads/{branch}"
    if _retry(lambda: requests.get(url, headers=_headers(), timeout=15)).ok:
        return
    resp = requests.get(
        f"{GITHUB_API}/repos/{_repo()}/git/refs/heads/{MAIN_BRANCH}",
        headers=_headers(), timeout=15,
    )
    resp.raise_for_status()
    sha = resp.json()['object']['sha']
    requests.post(
        f"{GITHUB_API}/repos/{_repo()}/git/refs",
        headers=_headers(),
        json={'ref': f'refs/heads/{branch}', 'sha': sha},
        timeout=15,
    ).raise_for_status()


def _ensure_ci_fix_branch() -> None:
    """ci-fix-log 分支不存在时从 main 创建。"""
    ensure_branch(CI_FIX_BRANCH)


def read_file(path: str, branch: str = CI_FIX_BRANCH, repo: str = '') -> str:
    """从指定分支读取文件，不存在返回空字符串。"""
    url = f"{GITHUB_API}/repos/{repo or _repo()}/contents/{path}"
    token = _knowledge_token() if repo else _token()
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json',
    }
    resp = _retry(lambda: requests.get(url, headers=headers, params={'ref': branch}, timeout=30))
    # 403：知识库仓 private 且没有可用 token。它与「文件不存在」一样是
    # 可选输入缺失，返回空串让调用方降级，而不是把整个阶段弄挂。
    if resp.status_code in (403, 404):
        return ''
    resp.raise_for_status()
    return base64.b64decode(resp.json()['content']).decode('utf-8')


def write_file(path: str, content: str, message: str, branch: str = CI_FIX_BRANCH,
               repo: str = '') -> None:
    """向指定分支写入文件（自动处理创建/更新）。"""
    target_repo = repo or _repo()
    token = _knowledge_token() if repo else _token()
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json',
    }
    if not repo:
        if branch == CI_FIX_BRANCH:
            _ensure_ci_fix_branch()
        else:
            ensure_branch(branch)
    url = f"{GITHUB_API}/repos/{target_repo}/contents/{path}"
    encoded = base64.b64encode(content.encode('utf-8')).decode('ascii')

    def _put():
        # 每次尝试都重新取 sha：上一次尝试若已在服务端生效，旧 sha 会让这次撞 409
        sha = None
        head = requests.get(url, headers=headers, params={'ref': branch}, timeout=30)
        if head.ok:
            sha = head.json().get('sha')
        payload: dict = {'message': message, 'content': encoded, 'branch': branch}
        if sha:
            payload['sha'] = sha
        return requests.put(url, headers=headers, json=payload, timeout=30)

    _retry(_put).raise_for_status()


# ── per-PR 路径（ci-fix-log 分支）───────────────────────────────────────

def analysis_path(pr_number: int) -> str:
    return f"ci-fix-log/{pr_number}/ci-analysis.md"


def fix_summary_path(pr_number: int) -> str:
    return f"ci-fix-log/{pr_number}/code-fix-summary.md"


def fix_notified_path(pr_number: int) -> str:
    return f"ci-fix-log/{pr_number}/fix-notified"


def derived_dockerfile_path(pr_number: int) -> str:
    """build 阶段反推出的最终 Dockerfile 内容（arm 冻结版 → amd64 更新版）。"""
    return f"ci-fix-log/{pr_number}/derived-dockerfile"


def dockerfile_target_path(pr_number: int) -> str:
    """被修复的 Dockerfile 在源仓库中的相对路径（如 AI/mlflow/3.12.0/Dockerfile）。"""
    return f"ci-fix-log/{pr_number}/dockerfile-target"


def build_log_path(pr_number: int, arch: str) -> str:
    return f"ci-fix-log/{pr_number}/build-log-{arch}.md"


def is_fix_notified(pr_number: int) -> bool:
    return bool(read_file(fix_notified_path(pr_number), branch=CI_FIX_BRANCH))


def mark_fix_notified(pr_number: int) -> None:
    write_file(fix_notified_path(pr_number), "notified",
               f"fix-notified: PR #{pr_number}", branch=CI_FIX_BRANCH)


def retest_path(pr_number: int, head_sha: str) -> str:
    """按 PR + head_sha 记录「已评论 /retest」的标记（sha 变了即允许再次重试）。"""
    return f"ci-fix-log/{pr_number}/retest-{head_sha[:12]}"


def is_retest_notified(pr_number: int, head_sha: str) -> bool:
    if not head_sha:
        return False
    return bool(read_file(retest_path(pr_number, head_sha), branch=CI_FIX_BRANCH))


def mark_retest_notified(pr_number: int, head_sha: str) -> None:
    write_file(retest_path(pr_number, head_sha), "retested",
               f"retest-notified: PR #{pr_number} @ {head_sha[:12]}",
               branch=CI_FIX_BRANCH)


def exhausted_path(pr_number: int) -> str:
    """「已跑满自动修复预算、转人工」标记（Monitor 据此不再 dispatch）。"""
    return f"ci-fix-log/{pr_number}/exhausted"


def is_exhausted(pr_number: int) -> bool:
    return bool(read_file(exhausted_path(pr_number), branch=CI_FIX_BRANCH))


def mark_exhausted(pr_number: int, runs_done: int, reason: str) -> None:
    write_file(exhausted_path(pr_number),
               f"runs={runs_done}\nreason={reason}\n",
               f"exhausted: PR #{pr_number} after {runs_done} ci-fix run(s)",
               branch=CI_FIX_BRANCH)


def failure_type(analysis: str) -> str:
    """从分析报告提取「失败类型」字段并归一化（如 'infra-error'）。

    兼容半角/全角冒号；取不到返回空字符串。
    """
    m = re.search(r'失败类型\s*[:：]\s*([A-Za-z0-9_-]+)', analysis or '')
    return m.group(1).strip().lower() if m else ''


# ── 共享知识库（独立知识库仓的 main 分支）─────────────────────────────────

# 知识库单独成仓：CI 修复组件的失败模式沉淀写到这里，由 KB_TOKEN 授权。
# 未配置时回退到本仓，便于单测与首次接入。
KNOWLEDGE_REPO = os.environ.get(
    'KB_REPO', 'cosdt/openeuler-docker-images-KonwledgeBase'
)
KNOWLEDGE_PATH = "failure-patterns/ci-failure-patterns.md"


def _knowledge_repo() -> str:
    """知识库仓；显式关闭（KB_REPO=off）时回退本仓。"""
    value = (KNOWLEDGE_REPO or '').strip()
    if value.lower() in ('off', 'none', 'local'):
        return _repo()
    return value


def _knowledge_token() -> str:
    """知识库写权限专用 token，回退到通用 token。"""
    return (os.environ.get('KB_TOKEN') or '').strip() or _token()

KNOWLEDGE_HEADER = """\
# CI 失败模式知识库

> **按失败模式分类**，每个模式包含：典型报错、根因分析、修复方法、历史案例。
> 处理新失败 PR 时，**用报错关键词搜索对应章节**，直接找到修复方法。

"""


def read_knowledge() -> str:
    """从知识库仓的 main 分支读取失败模式知识库。"""
    return read_file(KNOWLEDGE_PATH, branch=MAIN_BRANCH, repo=_knowledge_repo())


def _extract_field(text: str, field: str) -> str:
    for line in text.splitlines():
        if field in line and ':' in line:
            val = line.split(':', 1)[-1].strip().lstrip('*').strip()
            if val:
                return val
    return ''


def _extract_section(text: str, heading: str) -> str:
    lines = text.splitlines()
    capturing = False
    result = []
    for line in lines:
        if re.match(r'#+\s*' + re.escape(heading), line):
            capturing = True
            continue
        if capturing:
            if line.startswith('#'):
                break
            result.append(line)
    return '\n'.join(result).strip()[:300]


def _build_case_line(pr_number: int, changed_files: str, fix_desc: str) -> str:
    """构造一条历史案例行，如：- PR #2266: `AI/mlflow/3.12.0` — 添加 shadow 依赖"""
    # 取第一个反引号包裹的路径，或第一行去掉前缀
    file_match = re.search(r'`([^`]+)`', changed_files)
    if file_match:
        file_path = file_match.group(1)
    else:
        first = changed_files.split('\n')[0].lstrip('- ').strip()
        file_path = first.split(':')[0].strip() if ':' in first else first
    short_desc = (fix_desc.split('\n')[0].strip())[:60]
    return f'- PR #{pr_number}: `{file_path}` — {short_desc}'


def _count_patterns(content: str) -> int:
    return len(re.findall(r'^## 模式\d+[：:]', content, re.MULTILINE))


def _insert_case_into_pattern(content: str, pattern_num: int, case_line: str) -> str | None:
    """
    在指定模式章节的"历史案例"列表末尾插入 case_line。
    找不到该模式章节时返回 None。
    """
    pattern_id = f'{pattern_num:02d}'
    lines = content.splitlines(keepends=True)

    # 定位模式章节起止行
    section_start = None
    for i, line in enumerate(lines):
        if re.match(rf'^## 模式{pattern_id}[：:]', line):
            section_start = i
            break
    if section_start is None:
        return None

    section_end = len(lines)
    for i in range(section_start + 1, len(lines)):
        if re.match(r'^## ', lines[i]):
            section_end = i
            break

    # 在章节内找 **历史案例**: 后的最后一条列表项
    cases_heading_idx = None
    last_case_idx = None
    for i in range(section_start, section_end):
        stripped = lines[i].rstrip()
        if '**历史案例**' in stripped:
            cases_heading_idx = i
        elif cases_heading_idx is not None and stripped.strip().startswith('- '):
            last_case_idx = i

    insert_after = last_case_idx if last_case_idx is not None else cases_heading_idx
    if insert_after is None:
        return None

    lines.insert(insert_after + 1, case_line + '\n')
    return ''.join(lines)


def _append_new_pattern(content: str, pr_number: int, title: str, keywords: str,
                        root_cause: str, fix_desc: str, case_line: str) -> str:
    """在知识库末尾追加一个全新的模式章节。"""
    next_num = _count_patterns(content) + 1
    pattern_id = f'{next_num:02d}'
    keywords = keywords or '(待补充)'
    root_cause = root_cause or '(待补充)'
    fix_desc = fix_desc or '(待补充)'

    section = f"""
---

## 模式{pattern_id}：{title}

**症状关键词**: {keywords}

**根因**: {root_cause}

**修复方法**: {fix_desc}

**历史案例**:
{case_line}
"""
    return content.rstrip('\n') + '\n' + section


def append_pattern(pr_number: int, repo: str, analysis: str, fix_summary: str) -> None:
    """
    将新 PR 的失败模式写入 main 分支知识库：
    - 若分析报告标注匹配已有模式，向该模式的"历史案例"追加一行；
    - 若标注为新模式，在文件末尾新建模式章节。
    """
    # 从分析报告提取归类字段
    match_field = _extract_field(analysis, '知识库匹配')   # e.g. '模式05' or '新模式'
    new_title    = _extract_field(analysis, '新模式标题')
    new_keywords = _extract_field(analysis, '新模式症状关键词')
    root_cause   = _extract_section(analysis, '根因定位')

    # 从修复摘要提取
    fix_desc      = _extract_section(fix_summary, '修复的问题')
    changed_files = _extract_section(fix_summary, '修改的文件')

    case_line = _build_case_line(pr_number, changed_files, fix_desc)

    existing = read_knowledge()
    if not existing:
        existing = KNOWLEDGE_HEADER

    updated = None

    # 尝试匹配已有模式
    num_match = re.search(r'(\d+)', match_field) if match_field else None
    if num_match and '新模式' not in match_field:
        pattern_num = int(num_match.group(1))
        updated = _insert_case_into_pattern(existing, pattern_num, case_line)
        if updated is None:
            # 模式章节在文件中找不到，退化为新建
            pass

    # 新模式或插入失败时，新建章节
    if updated is None:
        title = new_title or _extract_field(analysis, '失败类型') or '未分类失败'
        updated = _append_new_pattern(existing, pr_number, title, new_keywords,
                                      root_cause, fix_desc, case_line)

    try:
        write_file(
            KNOWLEDGE_PATH,
            updated,
            f'knowledge: add pattern from {repo} PR #{pr_number}',
            branch=MAIN_BRANCH,
            repo=_knowledge_repo(),
        )
    except requests.HTTPError as error:
        # 写知识库失败（多为 private 仓无 token）不该让修复链路失败：
        # 诊断与修复本身已经完成，只是这一次的模式没沉淀下去。
        status = getattr(error.response, 'status_code', '?')
        print(f'[knowledge] cannot append pattern ({status}): {error}', file=sys.stderr)
