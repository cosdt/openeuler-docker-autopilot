"""关闭「应用不存在」升级 Issue 的纯函数单测（不联网）。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.utils import close_missing_app_issues as closer  # noqa: E402


def test_parse_upgrade_app():
    title = "【自动升级需求】upgrade tacker-horizon to 14.0.0 on openEuler 24.03-LTS-SP4"
    assert closer.parse_upgrade_app(title) == "tacker-horizon"


def test_parse_ignores_other_title_shapes():
    assert closer.parse_upgrade_app("【自动升级需求】upgrade openEuler to 24.03-LTS-SP4") is None
    assert closer.parse_upgrade_app("【自动升级需求】add foo 1.0.0 docker image on openEuler 24.03") is None
    assert closer.parse_upgrade_app("普通 Issue 标题") is None


def test_is_missing_checks_all_three_sources():
    kwargs = {
        "manifest": {"diskann"},
        "docker": {"caffe"},
        "conda": {"numpy"},
    }
    assert closer.is_missing("diskann", **kwargs) is False
    assert closer.is_missing("CAFFE", **kwargs) is False
    assert closer.is_missing("numpy", **kwargs) is False
    assert closer.is_missing("tacker-horizon", **kwargs) is True


def test_manifest_names_reads_all_target_shapes(tmp_path):
    apps = tmp_path / "upgrade-apps.yml"
    apps.write_text(
        """
apps:
  - name: diskann
    docker:
      app: diskann
      domain: AI
  - conda:
      package: numpy
  - create:
      app: Neo4j
      domain: Database
""",
        encoding="utf-8",
    )
    names = closer.manifest_names(apps)
    assert "diskann" in names
    assert "numpy" in names
    assert "neo4j" in names


def test_manifest_names_includes_aliases(tmp_path):
    apps = tmp_path / "upgrade-apps.yml"
    apps.write_text(
        """
apps:
  - name: Python
    aliases:
      - cpython
    docker:
      app: python
      domain: Others
""",
        encoding="utf-8",
    )
    names = closer.manifest_names(apps)
    assert "cpython" in names
    assert "python" in names
