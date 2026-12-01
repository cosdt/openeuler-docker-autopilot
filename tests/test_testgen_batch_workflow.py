"""场景四批量入口的编排结构回归。"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

WORKFLOW = ROOT / '.github' / 'workflows' / 'generate_test_scripts_batch.yml'


def _workflow():
    data = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))
    assert isinstance(data, dict)
    return data


def _trigger(data):
    return data.get('on', data.get(True))


def _squash(value) -> str:
    return ' '.join(str(value).split())


def test_manual_dispatch_only_with_required_apps():
    trigger = _trigger(_workflow())
    assert 'schedule' not in trigger
    dispatch = trigger['workflow_dispatch']['inputs']
    assert dispatch['apps']['required'] is True
    assert dispatch['batch_size']['default'] == '6'
    assert dispatch['concurrency']['default'] == '4'
    assert dispatch['timeout_seconds']['default'] == '900'


def test_single_job_runs_the_batch_stage():
    workflow = _workflow()
    assert list(workflow['jobs']) == ['generate']
    text = _squash(workflow['jobs']['generate']['steps'])
    assert 'scripts/harness/testgen_batch.py' in text
    assert '--batch-index' in text
    assert 'GITCODE_TOKEN' in text


def test_target_repo_is_pinned_to_gitcode_images():
    text = WORKFLOW.read_text(encoding='utf-8')
    assert 'TARGET_REPO: openeuler/openeuler-docker-images' in text
    assert 'TARGET_BRANCH: master' in text
    assert 'gitcode.com/${TARGET_REPO}.git' in text


def test_workflow_does_not_touch_dockerfiles():
    text = _squash(_trigger(_workflow()))
    assert 'Dockerfile' not in text
