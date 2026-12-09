<!-- oe-app-note:auto:13.4.0/24.03-lts-sp4 -->
## 自动沉淀：13.4.0 / 24.03-lts-sp4

Grafana 13.4.0 enterprise RPM %post/%posttrans use `find` to chmod /etc/grafana and copy /usr/share/grafana/data/plugins-bundled to /var/lib/grafana/plugins-bundled. The minimal openEuler base lacks findutils, so `yum install -y findutils` must precede the RPM install or the scriptlet fails (exit 127) and bundled plugins are missing. The dl.grafana.com enterprise/release RPM URL pattern (grafana-enterprise-<ver>-1.<x86_64|aarch64>.rpm) stays valid for 13.4.0 on both arches; keep TARGETARCH->BUILDARCH mapping. Watch for a trailing space after the backslash on the arm64 BUILDARCH line, which breaks the continuation.
<!-- /oe-app-note:auto -->
