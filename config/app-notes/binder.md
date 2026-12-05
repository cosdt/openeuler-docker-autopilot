<!-- oe-app-note:auto:0.2.0/24.03-lts-sp4 -->
## 自动沉淀：0.2.0 / 24.03-lts-sp4

BinderHub 0.2.0 无 PyPI 发布，需从 GitHub tag 源码安装；其 setup.py 在安装时会执行 `npm install && npm run webpack`，因此必须用 dnf 提供 nodejs/npm，并在 OpenSSL 3 的 Node 上设置 `NODE_OPTIONS=--openssl-legacy-provider`，否则 webpack 3 会因 MD4 报 `ERR_OSSL_EVP_UNSUPPORTED`。上游 0.2.0 官方镜像另固定了 Python 3.6 依赖（pycurl 7.43.0.1/tornado 5.0/jupyterhub 1.0.0/jsonschema 2.6.0），在 openEuler 24.03 的 python3 上与这些旧依赖不兼容，故采用仓库默认的 requirements 安装。另需注意：目录名 binder 历史上对应 kupferlauncher/keybinder（GTK3），与看板契约的 jupyterhub/binderhub 是两个项目，keybinder-3.0 并不存在 v0.2.0 tag。
<!-- /oe-app-note:auto -->
