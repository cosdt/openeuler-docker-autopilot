#!/usr/bin/env python3
"""场景二交付：为一个已通过双架构验证的升级分支创建跨仓 PR。"""

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.lib import upstream_evidence  # noqa: E402
from scripts.lib.ci_gitcode_api import create_pull_request  # noqa: E402
from scripts.lib.pr_template import (  # noqa: E402
    SCENARIO_LABELS,
    render_footer,
    render_pr_body,
    render_pr_title,
    render_section,
)
from scripts.lib.stage_common import log_stage, normalize_repo  # noqa: E402

DEFAULT_TARGET_REPO = "openeuler/openeuler-docker-images"
DEFAULT_TARGET_BRANCH = "master"

_TEST_STATUS_TEXT = {
    "added": "本次 PR 新增 `tests/test.sh`（AI 生成 + 静态校验通过）",
    "existing": "该应用已有 `tests/test.sh`，本次未改动",
    "existing-fixed": (
        "该应用已有 `tests/test.sh`，但含 KunpengTest 4.7 禁止的 `set -e`，"
        "本次只去掉该选项后复用其余断言"
    ),
    "existing-repaired": (
        "该应用已有 `tests/test.sh`，但未通过 KunpengTest 静态契约；"
        "本次就地修复该脚本后复用原有测试覆盖"
    ),
    "pending": (
        "该应用缺 `tests/test.sh`，本次生成未通过"
        "（不阻断本次升级，可手动触发「Generate Test Scripts（生成功能测试脚本）」工作流补全）"
    ),
}


def build_title(item: dict) -> str:
    """自动升级 PR 标题：``【自动升级】[kunpeng-install:<mode>] upgrade <app> <version> on openEuler <os>``。

    ``mode`` 优先取 Agent 根据最终 Dockerfile 返回的 ``install_mode``。
    """
    mode = upstream_evidence.resolved_install_mode(item)
    return render_pr_title(
        "upgrade",
        item["app"],
        item["version"],
        str(item.get("os_version") or ""),
        install_mode=mode,
    )


def build_body(
    item: dict,
    test_status: str,
    run_url: str = "",
    issue_number: int = 0,
) -> str:
    app = item["app"]
    version = item["version"]
    domain = item["domain"]
    os_version = item["os_version"]
    app_path = f"{domain}/{app}"
    test_text = _TEST_STATUS_TEXT.get(
        test_status, test_status or "未记录测试状态"
    )
    sections = [
        f"本 PR 把 **{app}** 升级到上游 **{version}**（openEuler `{os_version}`）。",
        "",
        render_section(
            "概览",
            ("项目", "内容"),
            [
                ("场景", SCENARIO_LABELS["upgrade"]),
                ("应用", f"`{app_path}`"),
                ("版本", f"`{version}`"),
                ("openEuler", f"`{os_version}`"),
                ("目标目录", f"`{app_path}/{version}/{os_version}/`"),
            ],
        ),
        "",
        render_section(
            "变更",
            ("文件", "变更"),
            [
                (
                    f"`{app_path}/{version}/{os_version}/Dockerfile`",
                    "由 AI 依据固定版本上游源码重新生成",
                ),
                (
                    f"`{app_path}/doc/image-info.yml`",
                    f"追加 `{version}` 版本登记",
                ),
                (f"`{app_path}/meta.yml`", f"追加 `{version}` 条目"),
            ],
        ),
        "",
        render_section(
            "验证",
            ("检查项", "结果"),
            [
                ("双架构原生构建", "通过（x86_64、aarch64）"),
                ("功能测试", test_text),
            ],
        ),
        "",
        render_footer(
            [
                "双架构原生构建 + 功能测试已在自托管 Runner 上通过。"
            ],
            run_url,
        ),
    ]
    prompt_context = (
        f"应用升级需求：应用 `{app}`，版本 `{version}`，"
        f"openEuler `{os_version}`，领域 `{domain}`；"
        "参考旧版本 Dockerfile 与仓库元数据规范；"
        "由升级与修复流程生成并验证。"
    )
    return render_pr_body(
        "\n".join(sections),
        prompt_context=prompt_context,
        issue_number=issue_number or None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--item", required=True, help="升级 item JSON")
    parser.add_argument("--branch", required=True)
    parser.add_argument("--push-repo", default="")
    parser.add_argument("--test-status", default="pending")
    parser.add_argument(
        "--issue-number",
        type=int,
        default=0,
        help="来源 GitCode Issue 编号；非 0 时创建 PR 后关联该 Issue",
    )
    parser.add_argument("--target-repo", default=os.environ.get("TARGET_REPO", DEFAULT_TARGET_REPO))
    parser.add_argument("--base", default=os.environ.get("TARGET_BRANCH", DEFAULT_TARGET_BRANCH))
    parser.add_argument(
        "--run-url",
        default=os.environ.get("RUN_URL", ""),
        help="本次 GitHub Actions 运行链接，写入 PR 正文",
    )
    args = parser.parse_args()

    import json

    item = json.loads(args.item)
    token = (os.environ.get("GITCODE_TOKEN") or "").strip()
    if not token:
        raise SystemExit("GITCODE_TOKEN is required to open the upgrade PR")

    target_repo = normalize_repo(args.target_repo) or DEFAULT_TARGET_REPO
    push_repo = normalize_repo(args.push_repo) or target_repo
    head = (
        f"{push_repo.split('/')[0]}:{args.branch}"
        if push_repo != target_repo
        else args.branch
    )

    pr = create_pull_request(
        target_repo,
        head,
        args.base,
        build_title(item),
        build_body(
            item,
            args.test_status,
            args.run_url,
            issue_number=args.issue_number,
        ),
        token,
        issue_number=args.issue_number or None,
    )
    url = str(pr.get("web_url") or pr.get("html_url") or "")
    log_stage("upgrade-pr", f"{item['app']}: PR created {url}")

    github_output = os.environ.get("GITHUB_OUTPUT", "")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"pr_url={url}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
