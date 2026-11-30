<!-- oe-app-note:auto:5.78-109.0/24.03-lts-sp4 -->
## 自动沉淀：5.78-109.0 / 24.03-lts-sp4

InterProScan 5.78-109.0 发布物在 ftp.ebi.ac.uk/pub/software/unix/iprscan/5/5.78-109.0/alt/ 拆分为 core(136M)/bin(38M)/data(6.4G)/mgbin/mgdata。core 包已含 interproscan.sh、interproscan-5.jar、lib/、bin/、work/ 但不含 data/；bin/ 下捆绑的 phobius/tmhmm/signalp/cdd/panther/gene3d/hmmer 等原生引擎均为 x86_64 ELF（EM_X86_64），上游无 aarch64 变体，src/ 仅提供 prints/sfld/ncoils 源码。因此 arm64 只能通过 interproscan.sh -version（Java 透传 interproscan-5.jar）验证版本，真实分析在 arm64 不可用；做该应用 arm64 镜像前须先确认上游 ARM 原生产物，否则属于架构伪支持。另注意 interproscan.properties 实际值为 temporary.file.directory=temp/${temporary.file.directory.suffix}（非 temp/），sed 前缀替换后为 /temp/${suffix}，故必须 mkdir -p /temp；且 python3.command=python3、perl.command=perl，python 软链并非 properties 必需。
<!-- /oe-app-note:auto -->
