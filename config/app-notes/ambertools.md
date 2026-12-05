<!-- oe-app-note:auto:26/24.03-lts-sp4 -->
## 自动沉淀：26 / 24.03-lts-sp4

AmberTools 26 源码需通过官方 CGI 表单（POST https://ambermd.org/cgi-bin/AmberTools26-get.pl，md5 370620f5ddb646e552a182ce8625b78e）获取，/downloads 下无静态 tar 包；解包目录为 ambertools26_src，run_cmake 默认安装到 /opt/ambertools26（不是 amber26），Python 位于 $AMBERHOME/miniconda，且上游 UseMiniconda 已要求 python=3.12。
<!-- /oe-app-note:auto -->
