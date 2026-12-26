"""场景二（应用自动升级）编排结构回归。"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
UPGRADE = ROOT / '.github' / 'workflows' / 'upgrade_upstream_versions.yml'
APP = ROOT / '.github' / 'workflows' / '_upgrade_app.yml'
AUDIT = ROOT / '.github' / 'workflows' / '_audit_app.yml'
ACTIONS = ROOT / '.github' / 'actions'
REPAIR = ROOT / '.github' / 'workflows' / 'repair_upgrade.yml'
CONDA = ROOT / '.github' / 'workflows' / 'conda_ecopkgs_pr.yml'


def _workflow(path: Path):
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    assert isinstance(data, dict)
    return data


def _trigger(data):
    return data.get('on', data.get(True))


def _squash(value) -> str:
    return ' '.join(str(value).split())


def test_manual_dispatch_only_app_and_version():
    trigger = _trigger(_workflow(UPGRADE))
    assert 'schedule' not in trigger
    inputs = trigger['workflow_dispatch']['inputs']
    assert set(inputs) >= {
        'app', 'version', 'apps_file', 'limit', 'audit_limit', 'runner_labels',
        'x64_runner_labels', 'arm64_runner_labels', 'max_parallel', 'evidence',
    }


def test_discover_uses_manual_versions_and_feeds_the_matrix():
    jobs = _workflow(UPGRADE)['jobs']
    assert list(jobs) == [
        'discover', 'upgrade', 'conda-upgrade', 'conda-cases', 'create-image',
        'plan-repairs', 'repair', 'audit', 'summary', 'finalize-issue',
    ]

    scan_text = _squash(jobs['discover']['steps'])
    assert 'upgrade_scan.py' in scan_text
    assert '--format github-output' in scan_text
    assert '--apps-file' in scan_text
    assert '--audit-limit' in scan_text
    assert '--evidence' in scan_text
    assert 'gitcode.com' in scan_text
    # 自动升级不再查询看板，版本由清单手动提供
    assert 'UPSTREAM_DASHBOARD_BASE' not in UPGRADE.read_text(encoding='utf-8')
    assert 'upstream_dashboard' not in scan_text

    upgrade = jobs['upgrade']
    assert upgrade['needs'] == 'discover'
    assert upgrade['uses'] == './.github/workflows/_upgrade_app.yml'
    assert upgrade['strategy']['matrix']['item'] == \
        '${{ fromJSON(needs.discover.outputs.updates) }}'
    assert upgrade['with']['item'] == '${{ toJSON(matrix.item) }}'
    # 并发与机器标签可由 dispatch 输入覆盖，默认用到全部 X64 / ARM64
    assert 'inputs.max_parallel' in upgrade['strategy']['max-parallel']
    assert 'inputs.x64_runner_labels' in upgrade['with']['x64_runner_labels']
    assert 'inputs.arm64_runner_labels' in upgrade['with']['arm64_runner_labels']

    audit = jobs['audit']
    assert audit['needs'] == 'discover'
    assert audit['uses'] == './.github/workflows/_audit_app.yml'
    assert audit['strategy']['matrix']['item'] == \
        '${{ fromJSON(needs.discover.outputs.audits) }}'
    assert audit['with']['item'] == '${{ toJSON(matrix.item) }}'
    # 审计链路同样按 config/app-notes 的预算跑修复与双架构校验
    assert audit['with']['build_timeout_minutes'] == \
        "${{ matrix.item.build_timeout_minutes || '180' }}"
    assert audit['with']['prepare_timeout_minutes'] == \
        "${{ matrix.item.prepare_timeout_minutes || '240' }}"
    # Issue 驱动的升级/审计 PR 都要把来源 Issue 透传到 PR 创建步骤
    assert upgrade['with']['issue_number'] == '${{ inputs.source_issue }}'
    assert audit['with']['issue_number'] == '${{ inputs.source_issue }}'


def test_finalize_job_writes_back_only_when_dispatched_from_an_issue():
    data = _workflow(UPGRADE)
    inputs = _trigger(data)['workflow_dispatch']['inputs']
    assert 'source_issue' in inputs
    assert inputs['source_issue']['required'] is False

    job = data['jobs']['finalize-issue']
    finalize_if = _squash(job['if'])
    assert 'always()' in finalize_if
    assert "inputs.source_issue != ''" in finalize_if
    text = _squash(job['steps'])
    assert 'upgrade-issue-finalize' in text
    assert '--issue-number' in text
    assert 'GITCODE_TOKEN' in text
    # 任一本轮 job 失败或取消都回写为 failure，Issue 保持打开
    assert 'failure|cancelled' in text
    # upgrade 矩阵失败但自动修复全部成功时，整体按成功回写
    assert 'PLAN_UNREPAIRABLE' in text
    assert 'unrepairable' in text
    assert 'REPAIR_RESULT}" != "success"' in text
    # 失败时把各失败 job 的关键日志一并贴进评论
    assert 'collect_failed_logs.py' in text
    assert '--failure-summary' in text


def test_conda_updates_are_registered_through_the_reusable_workflow():
    data = _workflow(UPGRADE)
    discover = data['jobs']['discover']
    assert 'conda_updates' in discover['outputs']
    scan_text = _squash(discover['steps'])
    assert 'conda-ecopkgs' in scan_text
    assert '--conda-repo' in scan_text
    assert '--os-version' in scan_text
    inputs = _trigger(data)['workflow_dispatch']['inputs']
    assert 'os_version' in inputs

    job = data['jobs']['conda-upgrade']
    assert job['needs'] == 'discover'
    assert job['uses'] == './.github/workflows/conda_ecopkgs_pr.yml'
    assert 'conda_updates' in _squash(job['if'])
    assert job['with']['items'] == '${{ needs.discover.outputs.conda_updates }}'
    assert job['with']['runner_arch'] == 'any'

    conda = _workflow(ROOT / '.github' / 'workflows' / 'conda_ecopkgs_pr.yml')
    trigger = _trigger(conda)
    assert 'workflow_call' in trigger
    assert trigger['workflow_call']['inputs']['items']['required'] is True
    assert trigger['workflow_call']['inputs']['runner_arch']['default'] == 'any'
    assert trigger['workflow_call']['inputs']['cases_only']['default'] == 'false'
    assert '--run-url' in _squash(conda['jobs']['open-pr']['steps'])

    # 版本无法登记的包，用 cases_only 只补 tests/cases.yml
    assert 'conda_case_backfills' in discover['outputs']
    cases_job = data['jobs']['conda-cases']
    assert cases_job['needs'] == 'discover'
    assert cases_job['uses'] == './.github/workflows/conda_ecopkgs_pr.yml'
    assert 'conda_case_backfills' in _squash(cases_job['if'])
    assert cases_job['with']['items'] == \
        '${{ needs.discover.outputs.conda_case_backfills }}'
    assert cases_job['with']['cases_only'] == 'true'


def test_missing_apps_dispatch_create_new_images():
    data = _workflow(UPGRADE)
    discover = data['jobs']['discover']
    assert 'new_images' in discover['outputs']

    job = data['jobs']['create-image']
    assert job['needs'] == 'discover'
    assert 'new_images' in _squash(job['if'])
    assert job['strategy']['matrix']['item'] == \
        '${{ fromJSON(needs.discover.outputs.new_images) }}'
    text = _squash(job['steps'])
    assert 'gh workflow run create_new_images.yml' in text
    assert 'operation=scenario_one' in text
    assert 'permissions' in data
    assert data['permissions']['actions'] == 'write'
    # 清单外软件：派发前分类领域，把 Issue 号传给场景一后立即结束，不等待占 Runner
    assert job['timeout-minutes'] <= 60
    assert 'actions/checkout' in text
    assert 'upgrade_new_image.py resolve' in text
    assert 'upgrade_new_image.py wait' not in text
    assert 'upgrade_new_image.py register' not in text
    assert 'source_run_id="upgrade-issue:${SOURCE_ISSUE}"' in text
    steps = job['steps']
    names = [step['name'] for step in steps]
    assert 'Wait for scenario one success' not in names
    assert 'Register app in software manifest' not in names

    upgrade = _workflow(ROOT / '.github' / 'workflows' / 'create_new_images.yml')
    register = upgrade['jobs']['register-upgrade-manifest']
    assert register['needs'] == ['deliver-fork-pr']
    assert register['permissions'] == {'contents': 'write'}
    register_text = _squash(register['steps'])
    assert 'upgrade_new_image.py register' in register_text
    assert 'startsWith(inputs.source_run_id, \'upgrade-issue:\')' in _squash(register['if'])


def test_arch_neutral_jobs_use_the_shared_oe_any_label():
    upgrade = _workflow(UPGRADE)['jobs']
    for name in ('discover', 'summary', 'finalize-issue', 'plan-repairs'):
        labels = _squash(upgrade[name]['runs-on'])
        assert 'oe-any' in labels, name
        assert 'UPGRADE_NEUTRAL_RUNNER_LABELS' in labels, name
    # create-image 依赖 x64 runner 上的 gh，保持 x64
    assert 'oe-image-x86' in _squash(upgrade['create-image']['runs-on'])

    app = _workflow(APP)
    jobs = app['jobs']
    # prepare 固定 X64：容器重放要先在 x86 上暴露问题，不跨架构漂移
    assert _squash(jobs['prepare']['runs-on']) == \
        '${{ fromJSON(inputs.x64_runner_labels) }}'
    assert _squash(jobs['open-pr']['runs-on']) == \
        '${{ fromJSON(inputs.neutral_runner_labels) }}'
    assert _trigger(app)['workflow_call']['inputs']['neutral_runner_labels']['default'] == \
        '["self-hosted","Linux","oe-any"]'
    # 生成阶段的工具链与容器重放跟随 runner 的真实架构
    prepare_text = _squash(jobs['prepare']['steps'])
    assert "runner.arch == 'ARM64'" in prepare_text
    assert 'OE_RUNNER_ARCH' in prepare_text
    # 架构相关 job 不跟着漂移
    assert _squash(jobs['validate-x86_64']['runs-on']) == \
        '${{ fromJSON(inputs.x64_runner_labels) }}'
    assert _squash(jobs['validate-aarch64']['runs-on']) == \
        '${{ fromJSON(inputs.arm64_runner_labels) }}'

    audit = _workflow(AUDIT)['jobs']
    # 审计/修复固定 x64：命令重放必须先落在 x86_64，不能跟随 oe-any 漂移
    assert _squash(audit['fix']['runs-on']) == \
        '${{ fromJSON(inputs.x64_runner_labels) }}'
    assert "'arch': 'x86_64'" in _squash(audit['fix']['steps'])
    assert _squash(audit['deliver']['runs-on']) == \
        '${{ fromJSON(inputs.runner_labels) }}'
    assert _squash(audit['validate-x86_64']['runs-on']) == \
        '${{ fromJSON(inputs.x64_runner_labels) }}'
    assert _squash(audit['validate-aarch64']['runs-on']) == \
        '${{ fromJSON(inputs.arm64_runner_labels) }}'


def test_repair_skips_replay_but_still_validates_and_opens_pr():
    jobs = _workflow(APP)['jobs']
    # 修复只修一轮：repair 模式不再重复 arm64 重放
    replay_if = _squash(jobs['replay-aarch64']['if'])
    assert "inputs.repair_run_id == ''" in replay_if
    for name in ('validate-x86_64', 'validate-aarch64', 'open-pr'):
        condition = _squash(jobs[name]['if'])
        assert "needs.replay-aarch64.result == 'skipped'" in condition, name
    pr_condition = _squash(jobs['open-pr']['if'])
    assert "needs.validate-x86_64.result == 'success'" in pr_condition
    assert "needs.validate-aarch64.result == 'success'" in pr_condition


def test_each_app_runs_prepare_dual_arch_validation_then_pr():
    jobs = _workflow(APP)['jobs']
    assert list(jobs) == [
        'prepare', 'replay-aarch64', 'validate-x86_64', 'validate-aarch64',
        'release-x86_64-builder', 'release-aarch64-builder', 'open-pr',
        'generate-other-os', 'upgrade-other-os',
    ]
    assert _squash(jobs['validate-x86_64']['runs-on']) == '${{ fromJSON(inputs.x64_runner_labels) }}'
    assert _squash(jobs['validate-aarch64']['runs-on']) == '${{ fromJSON(inputs.arm64_runner_labels) }}'
    # arm64 的机器只能换机器，不能换架构
    arm64_labels = _trigger(_workflow(APP))['workflow_call']['inputs']['arm64_runner_labels']['default']
    assert 'ARM64' in arm64_labels

    # 生成阶段的容器重放必须在两个架构上都跑：x64 prepare 之后再到 arm64 重放
    replay = jobs['replay-aarch64']
    assert replay['needs'] == 'prepare'
    assert _squash(replay['runs-on']) == '${{ fromJSON(inputs.arm64_runner_labels) }}'
    replay_text = _squash(replay['steps'])
    assert 'upgrade_repair.py' in replay_text
    assert '--mode replay' in replay_text
    assert '--arch aarch64' in replay_text
    # 重放可能推分支，必须完整克隆
    assert '--depth' not in replay_text
    for name in ('validate-x86_64', 'validate-aarch64'):
        assert jobs[name]['needs'] == ['prepare', 'replay-aarch64']

    for name in ('validate-x86_64', 'validate-aarch64'):
        text = _squash(jobs[name]['steps'])
        assert 'phase1-native-validate' in text
        assert 'task-spec' in text
        # builder 按应用隔离
        assert '--build-key' in text
        # 验证失败不开 PR，但证据要保留
        assert 'always()' in _squash(jobs[name])
        # continue-on-error 之后必须有显式断言，否则 open-pr 仍会执行
        assert 'Assert native validation passed' in text
    assert jobs['open-pr']['needs'] == [
        'prepare', 'replay-aarch64', 'validate-x86_64', 'validate-aarch64'
    ]
    # 验证失败不开 PR，但 repair 跳过 replay 时仍允许打开
    pr_if = _squash(jobs['open-pr']['if'])
    assert "needs.validate-x86_64.result == 'success'" in pr_if
    assert "needs.validate-aarch64.result == 'success'" in pr_if
    assert 'upgrade_open_pr.py' in _squash(jobs['open-pr']['steps'])
    assert '--issue-number' in _squash(jobs['open-pr']['steps'])
    assert '--run-url' in _squash(jobs['open-pr']['steps'])

    # 标题 OS 验证通过后触发生成/验证其他受支持 openEuler 版本
    generate = jobs['generate-other-os']
    generate_if = _squash(generate['if'])
    assert "needs.validate-x86_64.result == 'success'" in generate_if
    assert "needs.validate-aarch64.result == 'success'" in generate_if
    assert "needs.replay-aarch64.result == 'skipped'" in generate_if
    generate_text = _squash(generate['steps'])
    assert 'upgrade_secondary.py' in generate_text
    assert 'supported-os.yml' in generate_text
    other = jobs['upgrade-other-os']
    assert other['uses'] == './.github/workflows/_upgrade_secondary.yml'
    assert other['needs'] == [
        'prepare', 'replay-aarch64', 'validate-x86_64', 'validate-aarch64',
        'generate-other-os',
    ]
    assert other['strategy']['matrix'] == \
        '${{ fromJSON(needs.generate-other-os.outputs.matrix) }}'

    secondary = _workflow(
        ROOT / '.github' / 'workflows' / '_upgrade_secondary.yml'
    )
    secondary_jobs = secondary['jobs']
    assert list(secondary_jobs) == [
        'validate-x86_64', 'validate-aarch64',
        'release-x86_64-builder', 'release-aarch64-builder', 'record-result',
    ]
    assert 'upgrade_open_pr.py' in _squash(secondary_jobs['record-result']['steps'])
    secondary_pr_steps = _squash(secondary_jobs['record-result']['steps'])
    assert '--no-close-related-issue' not in secondary_pr_steps
    assert '--issue-number' in secondary_pr_steps
    assert 'Assert native validation passed' not in _squash(
        secondary_jobs['validate-x86_64']['steps']
    )

    # builder 状态卷不会随 job 释放，run 结束必须显式删除
    for name in ('release-x86_64-builder', 'release-aarch64-builder'):
        text = _squash(jobs[name]['steps'])
        assert 'phase1-native-release' in text
        assert '--run-id' in text
        # builder 按应用隔离，避免同 run 并发应用互删
        assert '--build-key' in text
        assert 'always()' in _squash(jobs[name])


def test_prepare_generates_tests_and_applies_the_upgrade():
    prepare = _workflow(APP)['jobs']['prepare']
    text = _squash(prepare['steps'])
    assert 'upgrade_apply.py' in text
    # 克隆统一走带重试的 action，且必须完整克隆：浅克隆推不到 GitCode
    assert './.github/actions/clone-retry' in text
    assert '--depth' not in text
    assert set(prepare['outputs']) >= {'branch', 'test_status', 'push_repo'}


def test_workflow_clones_retry_transient_network_failures():
    for path in (UPGRADE, APP, AUDIT):
        text = path.read_text(encoding='utf-8')
        assert 'git clone' not in text
        assert './.github/actions/clone-retry' in text


def test_knowledge_base_clone_is_optional_and_tolerates_a_missing_repo():
    """知识库只是提示输入，拿不到不能把整轮升级判失败。

    KB 仓已公开，克隆走匿名 URL；这里锁定两件事：读取不需要凭据，
    且每个检出点都带 optional: "true"，失败时由 action 降级为告警。
    """
    import yaml

    seen = 0
    for path in (UPGRADE, APP, AUDIT):
        text = path.read_text(encoding='utf-8')
        if 'Clone knowledge base' not in text:
            continue
        document = yaml.safe_load(text)
        for job in document['jobs'].values():
            for step in job.get('steps') or []:
                if step.get('name') != 'Clone knowledge base':
                    continue
                seen += 1
                with_ = step.get('with') or {}
                assert with_.get('optional') == 'true', path
                assert with_.get('destination') == 'knowledge-base'
                # 公开仓：读取不能带凭据，否则无权限的 token 会让 git 报
                # "Repository not found"（run 48510429886）。
                assert 'x-access-token' not in with_.get('url', ''), path

    assert seen >= 3

    action = yaml.safe_load((ACTIONS / 'clone-retry' / 'action.yml').read_text(encoding='utf-8'))
    assert 'optional' in action['inputs']
    script = action['runs']['steps'][0]['run']
    assert 'Repository not found' in script


def test_knowledge_write_token_falls_back_through_dispatch_token():
    """写知识库需要凭据：KB_TOKEN → DISPATCH_TOKEN → github.token。

    组织里 fine-grained PAT 要 owner 审批才能选中组织仓库，所以实际能用的是
    classic PAT + repo scope；DISPATCH_TOKEN 只是预留回退，当前并未配置。
    两级回退都要显式声明（workflow_call 未声明的 secret 传不进来）。
    """
    import yaml

    for path in (APP, AUDIT):
        document = yaml.safe_load(path.read_text(encoding='utf-8'))
        declared = document[True]['workflow_call']['secrets']
        assert 'KB_TOKEN' in declared, path
        assert 'DISPATCH_TOKEN' in declared, path
        assert declared['KB_TOKEN']['required'] is False, path

        text = path.read_text(encoding='utf-8')
        assert (
            'secrets.KB_TOKEN || secrets.DISPATCH_TOKEN || github.token' in text
        ), path


def test_no_legacy_runner_or_legacy_scripts_are_referenced():
    for path in (UPGRADE, APP):
        text = path.read_text(encoding='utf-8')
        assert 'scripts/harness/run.py' not in text
        assert 'anitya' not in text
        # 字面 runs-on: ubuntu-latest 会被新镜像结构测试拒绝
        assert 'runs-on: ubuntu-latest' not in text


def test_repair_reuses_the_pipeline_without_regenerating_the_branch():
    data = _workflow(REPAIR)
    inputs = _trigger(data)['workflow_dispatch']['inputs']
    assert set(inputs) >= {'source_run_id', 'app', 'instructions'}

    jobs = data['jobs']
    assert list(jobs) == ['repair']
    repair = jobs['repair']
    assert repair['uses'] == './.github/workflows/_upgrade_app.yml'
    assert repair['with']['repair_run_id'] == '${{ inputs.source_run_id }}'
    assert repair['with']['repair_instructions'] == '${{ inputs.instructions }}'


def test_conda_channel_gaps_fall_back_to_new_image_creation():
    data = _workflow(CONDA)
    trigger = _trigger(data)
    assert 'fallbacks' in trigger['workflow_call']['outputs']
    assert trigger['workflow_call']['outputs']['fallbacks']['value'] == \
        '${{ jobs.open-pr.outputs.fallbacks }}'

    jobs = data['jobs']
    assert 'create-fallback-images' in jobs
    fallback = jobs['create-fallback-images']
    assert fallback['needs'] == 'open-pr'
    condition = _squash(fallback['if'])
    assert 'always()' in condition
    assert "needs.open-pr.outputs.fallbacks != ''" in condition
    assert "needs.open-pr.outputs.fallbacks != '[]'" in condition

    # 渠道缺产物要写回退 JSON，并暴露为 reusable workflow 输出
    open_pr_text = _squash(jobs['open-pr']['steps'])
    assert '--fallback-out' in open_pr_text
    assert 'Export conda fallbacks' in open_pr_text

    fallback_text = _squash(fallback['steps'])
    assert 'conda_image_fallback.py' in fallback_text
    assert '--dispatch' in fallback_text
    assert '--publish' in fallback_text
    assert 'config/upgrade-apps.yml' in fallback_text

    script = (ROOT / 'scripts' / 'harness' / 'conda_image_fallback.py').read_text(
        encoding='utf-8'
    )
    assert 'create_new_images.yml' in script
    assert 'scenario_one' in script

    prepare = _workflow(APP)['jobs']['prepare']
    text = _squash(prepare['steps'])
    # repair 走已有分支上的修复脚本；首次生成只在非 repair 模式运行
    assert 'upgrade_repair.py' in text
    assert 'upgrade_apply.py' in text
    assert "inputs.repair_run_id == ''" in text
    # 失败运行的 task spec 与双架构 evidence 是 repair 的输入；升级链路与审计
    # 链路的 artifact 前缀不同，用通配一次取回
    assert "'pattern': '*-${{ inputs.app }}-${{ inputs.repair_run_id }}'" in text
    assert "'pattern': '*-evidence-${{ inputs.app }}-x86_64'" in text
    assert "'pattern': '*-evidence-${{ inputs.app }}-aarch64'" in text
    assert "'run-id': '${{ inputs.repair_run_id }}'" in text


def test_validation_failure_triggers_one_automatic_repair_round():
    jobs = _workflow(UPGRADE)['jobs']

    plan = jobs['plan-repairs']
    # 升级链路与审计链路都会推分支，两条链路的失败都要能被自动修复
    assert plan['needs'] == ['discover', 'upgrade', 'audit']
    assert 'always()' in _squash(plan['if'])
    assert "needs.upgrade.result == 'failure'" in _squash(plan['if'])
    assert "needs.audit.result == 'failure'" in _squash(plan['if'])
    assert set(plan['outputs']) >= {'count', 'matrix', 'unrepairable'}
    assert plan['outputs']['unrepairable'] == (
        '${{ steps.plan.outputs.unrepairable_count }}'
    )
    assert 'upgrade_plan_repairs.py' in _squash(plan['steps'])
    # 读 jobs API 需要 actions 权限；create-image 还需要 write 才能派发场景一
    assert 'actions: write' in UPGRADE.read_text(encoding='utf-8')

    repair = jobs['repair']
    assert repair['needs'] == ['upgrade', 'audit', 'plan-repairs']
    assert repair['uses'] == './.github/workflows/_upgrade_app.yml'
    assert 'always()' in _squash(repair['if'])
    # 修复复用失败运行的分支与 evidence，不再生成新分支
    assert repair['with']['repair_run_id'] == '${{ github.run_id }}'
    assert repair['with']['repair_instructions'] == '${{ matrix.instructions }}'
    # 只修一轮：plan-repairs 不依赖 repair，修复失败不会再次触发
    assert 'repair' not in plan['needs']


def test_upgrade_app_detects_aarch64_patch_after_generation_or_repair():
    prepare = _workflow(APP)['jobs']['prepare']
    assert prepare['outputs']['upstream_unsupported'] == (
        '${{ steps.upstream-arm.outputs.unsupported }}'
    )
    text = _squash(prepare['steps'])
    assert 'Detect upstream ARM source patch' in text
    assert '"aarch64.patch"' in text
    assert 'source-repo/${patch_path}' in text
    assert 'sys.argv[1]' in text


def test_audit_app_validates_both_arches_before_the_fix_pr():
    data = _workflow(AUDIT)
    jobs = data['jobs']
    assert list(jobs) == [
        'fix', 'replay-x86_64', 'replay-aarch64', 'test-published-image',
        'validate-x86_64', 'validate-aarch64',
        'release-x86_64-builder', 'release-aarch64-builder', 'deliver',
    ]

    fix_text = _squash(jobs['fix']['steps'])
    assert 'upgrade_audit.py' in fix_text
    assert '--prepare' in fix_text
    # PR 走 deliver，fix 阶段只推分支
    assert '--deliver' not in fix_text
    # 修复要推分支，必须完整克隆
    assert '--depth' not in fix_text
    assert 'upload-artifact' in fix_text
    assert set(jobs['fix']['outputs']) >= {
        'has_changes', 'branch', 'push_repo', 'dockerfile_changed',
        'tests_changed', 'has_tests', 'upstream_unsupported',
    }
    assert 'Detect upstream ARM source patch' in fix_text
    assert 'with_name("aarch64.patch")' in fix_text
    assert 'sys.argv[1]' in fix_text
    assert 'source-repo/${patch_path}' in fix_text
    assert '--issue-number' in fix_text
    # 长构建应用的预算来自 config/app-notes，经矩阵从上游 workflow 传入
    assert jobs['fix']['timeout-minutes'] == \
        '${{ fromJSON(inputs.prepare_timeout_minutes) }}'

    # 修复改动 Dockerfile 时：x86_64 命令重放 → arm64 重放 → 双架构校验
    for name, arch in (
        ('replay-x86_64', 'x86_64'), ('replay-aarch64', 'aarch64')
    ):
        text = _squash(jobs[name]['steps'])
        assert f'--arch {arch}' in text
        assert '--mode replay' in text
        assert 'upgrade_repair.py' in text
    assert jobs['replay-x86_64']['needs'] == 'fix'
    assert jobs['replay-aarch64']['needs'] == ['fix', 'replay-x86_64']
    assert 'dockerfile_changed' in _squash(jobs['replay-x86_64']['if'])
    assert "needs.replay-x86_64.result == 'success'" in \
        _squash(jobs['replay-aarch64']['if'])

    for name in ('validate-x86_64', 'validate-aarch64'):
        assert jobs[name]['needs'] == ['fix', 'replay-x86_64', 'replay-aarch64']
        assert jobs[name]['timeout-minutes'] == \
            '${{ fromJSON(inputs.build_timeout_minutes) }}'
        # 只有审计改动了 Dockerfile，且两轮重放都通过，才进入原生校验
        assert "needs.fix.outputs.dockerfile_changed == 'true'" in \
            _squash(jobs[name]['if'])
        assert "needs.replay-x86_64.result == 'success'" in \
            _squash(jobs[name]['if'])
        assert "needs.replay-aarch64.result == 'success'" in \
            _squash(jobs[name]['if'])
        text = _squash(jobs[name]['steps'])
        assert 'phase1-native-validate' in text
        assert 'task-spec' in text
        # builder 按应用隔离
        assert '--build-key' in text
        # 校验步骤是 continue-on-error，必须有显式断言让 job 失败
        assert 'Assert native validation passed' in text
        assert 'always()' in _squash(jobs[name])

    # Dockerfile 没问题：跳过重放/构建，直接拉已发布镜像跑测试
    published = jobs['test-published-image']
    assert published['needs'] == 'fix'
    published_if = _squash(published['if'])
    assert "needs.fix.outputs.dockerfile_changed != 'true'" in published_if
    assert "needs.fix.outputs.has_tests == 'true'" in published_if
    published_text = _squash(published['steps'])
    assert 'validate_published_image.py' in published_text
    assert '--architecture x86_64' in published_text

    arm64_labels = _trigger(data)['workflow_call']['inputs']['arm64_runner_labels']['default']
    assert 'ARM64' in arm64_labels

    deliver = jobs['deliver']
    # Dockerfile 改动走双架构校验；仅补测试走已发布镜像测试
    assert deliver['needs'] == [
        'fix', 'validate-x86_64', 'validate-aarch64', 'test-published-image',
    ]
    deliver_if = _squash(deliver['if'])
    assert '!cancelled()' in deliver_if
    assert "needs.fix.outputs.has_changes == 'true'" in deliver_if
    assert "needs.fix.outputs.dockerfile_changed == 'true'" in deliver_if
    assert "needs.validate-x86_64.result == 'success'" in deliver_if
    assert "needs.validate-aarch64.result == 'success'" in deliver_if
    assert "needs.test-published-image.result == 'success'" in deliver_if
    assert '--open-pr' in _squash(deliver['steps'])
    assert '--delivery' in _squash(deliver['steps'])
    assert '--issue-number' in _squash(deliver['steps'])
    assert 'RUN_URL' in _squash(deliver['steps'])

    # builder 状态卷不会随 job 释放，run 结束必须显式删除
    for name in ('release-x86_64-builder', 'release-aarch64-builder'):
        text = _squash(jobs[name]['steps'])
        assert 'phase1-native-release' in text
        assert '--run-id' in text
        # builder 按应用隔离，避免同 run 并发应用互删
        assert '--build-key' in text
        assert 'always()' in _squash(jobs[name])


def test_conda_delivery_uses_the_unified_bot_account():
    """docker / conda / Issue 统一到 vars.GITCODE_BOT_USERNAME，不再硬编码账号。"""
    text = CONDA.read_text(encoding='utf-8')
    assert 'm0_46560176' not in text
    assert 'GITCODE_BOT_USERNAME' in text
    assert 'fork_repo or GITCODE_BOT_USERNAME is required' in text

    trigger = _trigger(_workflow(CONDA))
    assert trigger['workflow_call']['inputs']['fork_repo']['default'] == ''
    assert trigger['workflow_dispatch']['inputs']['fork_repo']['default'] == ''


def test_issue_flows_split_issue_management_and_bot_tokens():
    """读/改 Issue 用专用 GITCODE_ISSUE_TOKEN，回评 / 提 PR 用 GITCODE_TOKEN。"""
    monitor = (
        ROOT / '.github' / 'workflows' / 'monitor_auto_upgrade_issues.yml'
    ).read_text(encoding='utf-8')
    assert 'GITCODE_ISSUE_TOKEN: ${{ secrets.GITCODE_ISSUE_TOKEN }}' in monitor
    assert 'GITCODE_TOKEN: ${{ secrets.GITCODE_TOKEN }}' in monitor
    # Issue 管理账号：构造 client 时作为 issue_token 传入。
    assert 'issue_token=(' in monitor
    assert 'os.environ.get("GITCODE_ISSUE_TOKEN")' in monitor

    client = (
        ROOT / 'scripts' / 'lib' / 'gitcode_client.py'
    ).read_text(encoding='utf-8')
    assert '_issue_token = (issue_token or "").strip() or token' in client
    assert 'if "/issues" in path and "/pulls/" not in path:' in client
