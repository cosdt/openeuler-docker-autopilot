#!/usr/bin/env python3
"""Probe openEuler mirrors and switch yum repo baseurl inside build containers.

The replay agents run ``docker run`` themselves, so the harness cannot rewrite
the repo file at container creation time.  Instead the prompt asks the agent to
run this helper after starting each stage container.  The helper probes the
candidate mirrors at runtime, picks the fastest one that actually serves the
required openEuler release/architecture, and rewrites ``/etc/yum.repos.d`` inside
the matching container(s).  The rewrite only affects the live replay container;
it is never written into the candidate Dockerfile.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

USER_AGENT = "openeuler-autopilot-container-mirror/1.0"
PROBE_TIMEOUT_SECONDS = 5.0
PROBE_MAX_BYTES = 2 * 1024 * 1024
DOCKER_TIMEOUT_SECONDS = 60

# Official openEuler endpoints only.  Third-party public mirrors often lag the
# latest SP release, lack ``everything``/``update`` or serve inconsistent CDN
# nodes; selecting them based on an OS-only speed test caused avoidable build
# failures.  Keep their URL patterns only for rewriting existing container repo
# files.
DEFAULT_MIRROR_ROOTS: tuple[str, ...] = (
    "https://dl-cdn.openeuler.openatom.cn",
    "https://repo.openeuler.org",
)
KNOWN_MIRROR_ROOTS: tuple[str, ...] = DEFAULT_MIRROR_ROOTS + (
    "https://mirrors.huaweicloud.com/openeuler",
    "https://repo.huaweicloud.com/openeuler",
    "https://mirrors.aliyun.com/openeuler",
    "https://mirrors.cloud.tencent.com/openeuler",
    "https://mirrors.ustc.edu.cn/openeuler",
    "https://mirrors.tuna.tsinghua.edu.cn/openeuler",
    "https://mirrors.bfsu.edu.cn/openeuler",
)


@dataclass(frozen=True)
class MirrorProbe:
    """Result of probing one mirror root."""

    root: str
    ok: bool
    status: int = 0
    speed: float = 0.0  # bytes per second
    bytes_read: int = 0
    elapsed: float = 0.0
    error: str = ""


def repo_dir_name(os_version: str) -> str:
    """Convert TaskSpec os_version (e.g. 24.03-lts-sp5) to repo directory."""

    value = str(os_version or "").strip()
    if value.lower().startswith("openeuler-"):
        value = value[len("openeuler-") :]
    if not value:
        raise ValueError("os_version is required")
    return f"openEuler-{value.upper()}"


def repo_repomd_path(os_version: str, arch: str) -> str:
    return (
        f"/{repo_dir_name(os_version)}/OS/{arch}/repodata/repomd.xml"
    )


# openEuler base images have these repositories enabled and packages such as
# GeoIP-devel live in ``everything``.  A mirror that only carries OS/EPOL is
# therefore not a complete replacement: switching to it silently loses packages
# (the image's skip_if_unavailable hides the 404 until yum install fails).
PROBE_REQUIRED_REPOS: tuple[str, ...] = (
    "everything",
    "EPOL/main",
    "update",
)


def mirror_repomd_url(root: str, os_version: str, arch: str) -> str:
    return root.rstrip("/") + repo_repomd_path(os_version, arch)


def _request(url: str, timeout: float) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        },
    )


def _primary_href(repomd: bytes) -> str:
    """Extract the primary metadata href from repomd.xml, if present."""

    try:
        root = ET.fromstring(repomd)
    except ET.ParseError:
        return ""
    for data in root.iter():
        if data.tag.rsplit("}", 1)[-1] != "data":
            continue
        if data.get("type") != "primary":
            continue
        for child in data:
            if child.tag.rsplit("}", 1)[-1] == "location":
                return str(child.get("href") or "")
    return ""


def primary_metadata_url(repomd_url: str, href: str) -> str:
    """Resolve a repomd ``location href`` relative to the repository root."""

    marker = "/repodata/"
    if marker in repomd_url:
        repo_base = repomd_url.rsplit(marker, 1)[0] + "/"
    else:
        repo_base = repomd_url
    return urllib.parse.urljoin(repo_base, href)


def _open_with_dns_retry(url: str, timeout: float):
    try:
        return urllib.request.urlopen(_request(url, timeout), timeout=timeout)
    except urllib.error.URLError as error:
        if not isinstance(getattr(error, "reason", None), socket.gaierror):
            raise
        return urllib.request.urlopen(_request(url, timeout), timeout=timeout)


def _probe_mirror(
    root: str,
    os_version: str,
    arch: str,
    *,
    timeout: float = PROBE_TIMEOUT_SECONDS,
    max_bytes: int = PROBE_MAX_BYTES,
) -> MirrorProbe:
    url = mirror_repomd_url(root, os_version, arch)
    try:
        with _open_with_dns_retry(url, timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            body = response.read(1024 * 1024)
    except urllib.error.HTTPError as error:
        return MirrorProbe(root, False, error.code, error=f"HTTP {error.code}")
    except Exception as error:  # noqa: BLE001 - probe failures are data
        return MirrorProbe(root, False, error=f"{type(error).__name__}: {error}")
    if status < 200 or status >= 300 or not body:
        return MirrorProbe(root, False, status, error="empty or non-2xx repomd")

    missing_repos: list[str] = []
    repo_dir = repo_dir_name(os_version)
    for repo in PROBE_REQUIRED_REPOS:
        repo_repomd_url = (
            root.rstrip("/")
            + f"/{repo_dir}/{repo}/{arch}/repodata/repomd.xml"
        )
        try:
            with _open_with_dns_retry(repo_repomd_url, timeout) as response:
                repo_status = int(getattr(response, "status", 200) or 200)
                repo_body = response.read(1024 * 1024)
            if (
                repo_status < 200
                or repo_status >= 300
                or not repo_body
            ):
                missing_repos.append(repo)
                continue
            repo_primary = _primary_href(repo_body)
            if not repo_primary:
                missing_repos.append(repo)
                continue
            primary_url = primary_metadata_url(repo_repomd_url, repo_primary)
            with _open_with_dns_retry(primary_url, timeout) as response:
                primary_status = int(getattr(response, "status", 200) or 200)
                primary_sample = response.read(1024)
            if (
                primary_status < 200
                or primary_status >= 300
                or not primary_sample
            ):
                missing_repos.append(repo)
        except Exception:  # noqa: BLE001 - missing repo disqualifies the mirror
            missing_repos.append(repo)
            continue
    if missing_repos:
        return MirrorProbe(
            root,
            False,
            status,
            error="missing repos: " + ", ".join(missing_repos),
        )

    primary = _primary_href(body)
    if not primary:
        return MirrorProbe(root, False, status, error="repomd has no primary href")
    primary_url = primary_metadata_url(url, primary)
    started = time.monotonic()
    deadline = started + timeout
    total = 0
    read_error = ""
    try:
        with _open_with_dns_retry(primary_url, timeout) as response:
            while total < max_bytes:
                try:
                    chunk = response.read(min(65536, max_bytes - total))
                except Exception as error:  # noqa: BLE001
                    read_error = f"{type(error).__name__}: {error}"
                    break
                if not chunk:
                    break
                total += len(chunk)
                if time.monotonic() >= deadline:
                    break
    except Exception as error:  # noqa: BLE001
        read_error = f"{type(error).__name__}: {error}"
    elapsed = max(time.monotonic() - started, 1e-6)
    if total <= 0:
        return MirrorProbe(
            root,
            False,
            status,
            elapsed=elapsed,
            error=read_error or "primary metadata download failed",
        )
    return MirrorProbe(
        root,
        True,
        status,
        speed=total / elapsed,
        bytes_read=total,
        elapsed=elapsed,
        error=read_error,
    )


def probe_mirrors(
    os_version: str,
    arch: str,
    *,
    roots: tuple[str, ...] = DEFAULT_MIRROR_ROOTS,
    timeout: float = PROBE_TIMEOUT_SECONDS,
    max_bytes: int = PROBE_MAX_BYTES,
) -> list[MirrorProbe]:
    """Probe candidate roots concurrently and return them fastest-first."""

    if not roots:
        return []
    workers = min(8, len(roots))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(
                _probe_mirror,
                root,
                os_version,
                arch,
                timeout=timeout,
                max_bytes=max_bytes,
            )
            for root in roots
        ]
        probes = [future.result() for future in futures]
    return sorted(
        probes,
        key=lambda probe: (
            0 if probe.ok else 1,
            -(probe.speed or 0.0),
            probe.root,
        ),
    )


def select_best(probes: list[MirrorProbe]) -> MirrorProbe | None:
    for probe in probes:
        if probe.ok and probe.speed > 0:
            return probe
    return None


_PROBE_CACHE: dict[tuple[str, str], str] = {}
_PROBE_CACHE_LOCK = threading.Lock()


def resolve_mirror_root(
    os_version: str,
    arch: str,
    *,
    roots: tuple[str, ...] = DEFAULT_MIRROR_ROOTS,
    timeout: float = PROBE_TIMEOUT_SECONDS,
    use_cache: bool = True,
) -> str:
    """Return the fastest usable mirror root, or '' when probing fails."""

    try:
        version_key = repo_dir_name(os_version)
    except ValueError:
        return ""
    key = (version_key, arch)
    if use_cache:
        with _PROBE_CACHE_LOCK:
            cached = _PROBE_CACHE.get(key)
        if cached is not None:
            return cached
    try:
        best = select_best(
            probe_mirrors(
                os_version,
                arch,
                roots=roots,
                timeout=timeout,
            )
        )
    except Exception:  # noqa: BLE001 - fail open to the image's default repo
        return ""
    if best is None:
        return ""
    with _PROBE_CACHE_LOCK:
        _PROBE_CACHE[key] = best.root
    return best.root


def clear_probe_cache() -> None:
    with _PROBE_CACHE_LOCK:
        _PROBE_CACHE.clear()


def _sed_expressions(
    root: str, roots: tuple[str, ...] = KNOWN_MIRROR_ROOTS
) -> list[str]:
    chosen = root.rstrip("/")
    if not chosen.startswith(("http://", "https://")):
        raise ValueError(f"mirror root must be http(s): {root!r}")
    if "'" in chosen:
        raise ValueError("mirror root must not contain single quotes")
    patterns: list[str] = []
    for candidate in (chosen, *roots):
        host_path = re.sub(r"^https?://", "", candidate.rstrip("/"))
        if not host_path:
            continue
        pattern = r"https?://" + re.escape(host_path) + "/"
        if pattern not in patterns:
            patterns.append(pattern)
    expressions = [f"-e 's#{pattern}#{chosen}/#g'" for pattern in patterns]
    expressions.append("-e 's/^metalink=/# metalink=/'")
    return expressions


DOCKERFILE_MIRROR_MARKER = "# autopilot: switch openEuler yum mirror"


def dockerfile_needs_mirror_injection(text: str) -> bool:
    if not text or DOCKERFILE_MIRROR_MARKER in text:
        return False
    for line in text.splitlines():
        match = re.match(
            r"(?i)^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", line
        )
        if match and match.group(1).lower() != "scratch":
            return True
    return False


def build_dockerfile_mirror_run(
    root: str, *, roots: tuple[str, ...] = KNOWN_MIRROR_ROOTS
) -> str:
    """Return a Dockerfile RUN block that rewrites yum repos in the build stage."""

    expressions = _sed_expressions(root, roots)
    lines = [
        DOCKERFILE_MIRROR_MARKER,
        "RUN set -eu; \\",
        "    for f in /etc/yum.repos.d/*.repo; do \\",
        '      [ -e "$f" ] || continue; \\',
        "      sed -i -E \\",
    ]
    lines.extend(f"        {expression} \\" for expression in expressions)
    lines.extend(
        [
            '        "$f"; \\',
            "    done; \\",
            "    rm -rf /var/cache/dnf /var/cache/yum 2>/dev/null || true",
        ]
    )
    return "\n".join(lines) + "\n"


def inject_mirror_into_dockerfile(
    text: str, root: str, *, roots: tuple[str, ...] = KNOWN_MIRROR_ROOTS
) -> str:
    """Inject the runtime mirror switch after every non-scratch FROM."""

    if not text or DOCKERFILE_MIRROR_MARKER in text:
        return text
    block = build_dockerfile_mirror_run(root, roots=roots).splitlines()
    out: list[str] = []
    changed = False
    for line in text.splitlines():
        out.append(line)
        match = re.match(
            r"(?i)^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", line
        )
        if match and match.group(1).lower() != "scratch":
            out.extend(block)
            changed = True
    if not changed:
        return text
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def build_repo_rewrite_script(
    root: str, *, roots: tuple[str, ...] = KNOWN_MIRROR_ROOTS
) -> str:
    """Return a POSIX sh script that rewrites yum repos inside one container."""

    chosen = root.rstrip("/")
    if not chosen.startswith(("http://", "https://")):
        raise ValueError(f"mirror root must be http(s): {root!r}")
    if "'" in chosen:
        raise ValueError("mirror root must not contain single quotes")
    sed_expressions = _sed_expressions(root, roots)

    lines = [
        "set -eu",
        "for f in /etc/yum.repos.d/*.repo; do",
        '  [ -e "$f" ] || continue',
        '  [ -e "$f.autopilot.bak" ] || cp "$f" "$f.autopilot.bak" 2>/dev/null || true',
        "  sed -i -E \\",
    ]
    lines.extend(f"    {expression} \\" for expression in sed_expressions)
    lines.extend(
        [
            '    "$f"',
            "done",
            "rm -rf /var/cache/dnf /var/cache/yum 2>/dev/null || true",
            'grep -HnE "^(baseurl|metalink)=" /etc/yum.repos.d/*.repo 2>/dev/null || true',
        ]
    )
    return "\n".join(lines) + "\n"


def _default_runner(*args, **kwargs):
    return subprocess.run(*args, **kwargs)


def list_matching_containers(
    container: str,
    *,
    docker_bin: str = "docker",
    runner=_default_runner,
) -> list[str]:
    """Return the main container and its ``-stageN`` sibling containers."""

    completed = runner(
        [docker_bin, "ps", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(detail or "docker ps failed")
    pattern = re.compile(
        rf"^{re.escape(container)}(?:-stage\d+|-builder\d*)?$"
    )
    names = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    return [name for name in names if pattern.match(name)]


def detect_os_version(
    container: str,
    *,
    docker_bin: str = "docker",
    runner=_default_runner,
) -> str:
    completed = runner(
        [
            docker_bin,
            "exec",
            container,
            "sh",
            "-c",
            "grep -hoE 'openEuler-[0-9][A-Za-z0-9._-]*' "
            "/etc/yum.repos.d/*.repo 2>/dev/null | head -n 1",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    value = (completed.stdout or "").strip().splitlines()
    if completed.returncode == 0 and value:
        return value[0]
    return ""


def rewrite_containers(
    containers: list[str],
    root: str,
    *,
    docker_bin: str = "docker",
    runner=_default_runner,
) -> tuple[list[str], dict[str, str]]:
    """Rewrite yum repo files in each container; return success and errors."""

    script = build_repo_rewrite_script(root)
    switched: list[str] = []
    errors: dict[str, str] = {}
    for name in containers:
        try:
            completed = runner(
                [docker_bin, "exec", "-i", name, "sh", "-s"],
                input=script,
                capture_output=True,
                text=True,
                timeout=DOCKER_TIMEOUT_SECONDS,
                check=False,
            )
        except Exception as error:  # noqa: BLE001
            errors[name] = f"{type(error).__name__}: {error}"
            continue
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            errors[name] = detail or f"exit code {completed.returncode}"
        else:
            switched.append(name)
    return switched, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True, help="main container name")
    parser.add_argument(
        "--os-version",
        default="",
        help="TaskSpec os_version, e.g. 24.03-lts-sp5 (auto-detected if omitted)",
    )
    parser.add_argument(
        "--arch", default=os.environ.get("RUNNER_ARCH", "x86_64").lower()
    )
    parser.add_argument(
        "--docker-bin", default=os.environ.get("DOCKER_BIN", "docker")
    )
    parser.add_argument(
        "--timeout", type=float, default=PROBE_TIMEOUT_SECONDS
    )
    args = parser.parse_args(argv)

    arch = args.arch
    if arch in {"amd64", "x64"}:
        arch = "x86_64"
    elif arch in {"arm64"}:
        arch = "aarch64"

    try:
        containers = list_matching_containers(
            args.container, docker_bin=args.docker_bin
        )
    except Exception as error:  # noqa: BLE001 - keep default source on failure
        print(f"[mirror] cannot list containers: {error}", file=sys.stderr)
        return 0
    if not containers:
        print(
            f"[mirror] no running container matches {args.container}; "
            "keep current source"
        )
        return 0

    os_version = args.os_version.strip()
    if not os_version:
        try:
            os_version = detect_os_version(
                containers[0], docker_bin=args.docker_bin
            )
        except Exception:  # noqa: BLE001
            os_version = ""
    if not os_version:
        print(
            f"[mirror] cannot determine openEuler version for {args.container}; "
            "keep current source",
            file=sys.stderr,
        )
        return 0

    try:
        repo_name = repo_dir_name(os_version)
    except ValueError as error:
        print(f"[mirror] {error}; keep current source", file=sys.stderr)
        return 0

    probes = probe_mirrors(os_version, arch, timeout=args.timeout)
    for probe in probes:
        if probe.ok:
            print(
                f"[mirror] {probe.root}: {probe.speed / 1024:.1f} KiB/s "
                f"({probe.bytes_read} bytes in {probe.elapsed:.2f}s)"
            )
        else:
            print(f"[mirror] {probe.root}: unavailable ({probe.error})")
    best = select_best(probes)
    if best is None:
        print(
            f"[mirror] no usable mirror for {repo_name}/{arch}; "
            "keep current source",
            file=sys.stderr,
        )
        return 0

    switched, errors = rewrite_containers(
        containers, best.root, docker_bin=args.docker_bin
    )
    for name in switched:
        print(f"[mirror] selected {best.root}; updated {name}")
    for name, detail in errors.items():
        print(f"[mirror] failed to update {name}: {detail}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
