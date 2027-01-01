"""Detect whether a Dockerfile installs upstream source or a prebuilt binary."""

from __future__ import annotations

import re


def _logical_instructions(content: str) -> str:
    """Join Dockerfile line continuations and drop comment-only lines."""
    instructions: list[str] = []
    parts: list[str] = []
    for raw in content.splitlines():
        stripped = raw.strip()
        if not parts and stripped.startswith("#"):
            continue
        line = raw.rstrip()
        if line.endswith("\\"):
            parts.append(line[:-1])
            continue
        parts.append(line)
        instructions.append(" ".join(parts))
        parts = []
    if parts:
        instructions.append(" ".join(parts))
    return "\n".join(instructions)


_PACKAGE_INSTALL_RE = re.compile(
    r"(?i)(?:^|[\s;&|()])"
    r"(?:dnf|microdnf|yum|apt-get|apt|zypper|apk|pacman)"
    r"\s+(?:-\S+\s+)*install\b[^;&|\n]*"
)
_SOURCE_BUILD_RE = re.compile(
    r"(?i)(?:^|[\s;&|()])"
    r"(?:make|gmake|cmake|ninja|meson|scons|bazel|"
    r"autoreconf|autoconf|automake|libtoolize|"
    r"\./configure|\./autogen\.sh|\./b2|"
    r"cargo\s+(?:build|install)|"
    r"go\s+(?:build|install)|"
    r"mvnw?|gradle|sbt|rustc|javac|"
    r"gcc|g\+\+|clang(?:\+\+)?|cc|"
    r"python[0-9.]*\s+setup\.py|"
    r"pip[0-9.]*\s+install\s+(?:-\S+\s+)*\.)"
    r"(?=$|[\s;&|()])"
)
_BINARY_INSTALL_PATTERNS = (
    r"/releases/download/",
    r"\.(?:rpm|deb|run|appimage)(?=$|[\s\"';|&])",
    r"(?:^|[\s;&|()])(?:rpm|dpkg)\s+-i\b",
    r"(?:^|[\s;&|()])(?:npm|pnpm|yarn)\s+"
    r"(?:(?:install|i|add)\s+(?:-g|--global)|global\s+add)\b",
    r"(?:^|[\s;&|()])pip[0-9.]*\s+install\b",
    r"(?:^|[\s;&|()])(?:conda|mamba)\s+install\b",
    r"(?:^|[\s;&|()])"
    r"(?:dnf|microdnf|yum|apt-get|apt|zypper|apk|pacman)"
    r"\s+(?:-\S+\s+)*install\b",
    r"(?:^|[\s;&|()])(?:curl|wget)\b",
    r"(?:^|[\s;&|()])(?:COPY|ADD)\s+[^\n]*\s+"
    r"/(?:usr/)?(?:local/)?s?bin(?:/|\s|$)",
)
_BINARY_INSTALL_RE = re.compile(
    "|".join(_BINARY_INSTALL_PATTERNS), re.IGNORECASE
)


def detect_install_mode(dockerfile_content: str) -> str:
    """Return ``binary`` for prebuilt installs, otherwise ``source``.

    Package-manager install clauses are stripped before checking source-build
    commands so installing ``gcc`` or ``make`` as a dependency does not hide
    an otherwise binary-only Dockerfile.  Source-build commands take priority
    when both download and compilation appear in one Dockerfile (for example
    downloading gosu plus compiling the application from source).
    """

    content = _logical_instructions(str(dockerfile_content or ""))
    source_probe = _PACKAGE_INSTALL_RE.sub(" ", content)
    if _SOURCE_BUILD_RE.search(source_probe):
        return "source"
    if _BINARY_INSTALL_RE.search(content):
        return "binary"
    return "source"
