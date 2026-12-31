#!/usr/bin/env python3
"""CLI facade for runtime container mirror probing/rewriting."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from scripts.lib.container_mirror import (  # noqa: E402,F401
    DEFAULT_MIRROR_ROOTS,
    DOCKER_TIMEOUT_SECONDS,
    DOCKERFILE_MIRROR_MARKER,
    PROBE_MAX_BYTES,
    PROBE_TIMEOUT_SECONDS,
    MirrorProbe,
    build_dockerfile_mirror_run,
    build_repo_rewrite_script,
    dockerfile_needs_mirror_injection,
    inject_mirror_into_dockerfile,
    list_matching_containers,
    main,
    mirror_repomd_url,
    primary_metadata_url,
    probe_mirrors,
    repo_dir_name,
    repo_repomd_path,
    resolve_mirror_root,
    rewrite_containers,
    select_best,
)

if __name__ == "__main__":
    raise SystemExit(main())
