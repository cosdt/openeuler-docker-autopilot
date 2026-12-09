<!-- oe-app-note:auto:9.6.0/24.03-lts-sp4 -->
## 自动沉淀：9.6.0 / 24.03-lts-sp4

Kibana ships official prebuilt linux-x86_64 and linux-aarch64 tarballs, so this image is binary-install (no source build / patch). The docker generator template (base/Dockerfile) was identical across v9.5.7..v9.6.0, but the generated bin/kibana-docker wrapper changes every release (config keys added/removed), so refresh it from src/dev/build/tasks/os_packages/docker_generator/resources/base/bin/kibana-docker at the target tag. The image intentionally removes findutils after setup, so kibana_env prints a harmless 'xargs: command not found' at startup.
<!-- /oe-app-note:auto -->
