<!-- oe-app-note:auto:3.18.3/24.03-lts-sp4 -->
## 自动沉淀：3.18.3 / 24.03-lts-sp4

libfuse 3.18.3 builds unchanged with the existing Meson flow; optional liburing/numa/udev/iconv are not required and only emit configure warnings. Note that 3.18.3 bumps the installed SONAME symlink to libfuse3.so.4 while the full file remains libfuse3.so.3.18.3, so tests hardcoding libfuse3.so.3 should be updated separately when validating upgrades to 3.18.x.
<!-- /oe-app-note:auto -->
