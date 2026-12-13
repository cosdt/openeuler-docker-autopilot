"""Shared pytest configuration.

Applies the ``slow`` marker to test modules that shell out to processes, so the
pull-request gate can run the fast tier with ``-m "not slow"`` while the full
suite stays available for pushes to the default branch and manual runs.

Tests that assert against the real knowledge base need ``KB_DIR``; they are
skipped rather than failed when the knowledge base is not checked out.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Modules that spawn processes or depend on POSIX-only behaviour.
_SLOW_MODULE_RE = re.compile(
    r"\bsubprocess\b|\bos\.symlink\b|/bin/sh|\bshutil\.which\b"
)

# Tests that read the real failure-patterns.yml. The knowledge base lives in a
# separate repository, so they only run where it is checked out.
_KNOWLEDGE_BASE_TESTS = frozenset(
    {
        "tests/test_generation_pipeline.py::"
        "test_fixer_prompt_inlines_only_the_matching_failure_patterns",
        "tests/test_generation_pipeline.py::"
        "test_fixer_prompt_does_not_expand_protocol_pattern_for_build_failure",
        "tests/test_legacy_agent_flow.py::"
        "test_legacy_fixer_prompt_inlines_only_verified_matching_knowledge",
    }
)


def _is_slow_module(path: Path) -> bool:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    return _SLOW_MODULE_RE.search(source) is not None


def _knowledge_base_available() -> bool:
    """True when the structured failure-patterns file can be read."""
    base = os.environ.get("KB_DIR", "").strip()
    if base:
        candidate = Path(base) / "failure-patterns" / "failure-patterns.yml"
    else:
        candidate = PROJECT_ROOT / "docs" / "failure-patterns.yml"
    return candidate.is_file()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    slow_cache: dict[str, bool] = {}
    knowledge_ready = _knowledge_base_available()
    for item in items:
        module_path = Path(str(item.fspath))
        key = module_path.name
        if key not in slow_cache:
            slow_cache[key] = _is_slow_module(module_path)
        if slow_cache[key]:
            item.add_marker(pytest.mark.slow)
        if not knowledge_ready and item.nodeid in _KNOWLEDGE_BASE_TESTS:
            item.add_marker(
                pytest.mark.skip(reason="knowledge base not checked out (KB_DIR)")
            )
