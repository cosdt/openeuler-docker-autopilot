<!-- oe-app-note:auto:11.5.0/24.03-lts-sp4 -->
## 自动沉淀：11.5.0 / 24.03-lts-sp4

Geant4 11.5.0 changed the installed tree: libraries install to `lib64` (not `lib`) and data/examples to `share/Geant4` without the version suffix, so LD_LIBRARY_PATH and the B1 WORKDIR must use those paths. Building with the same CMake flags as 11.4.x still works on openEuler 24.03-SP4 (cmake 3.31.12, gcc 12.3.1, system expat/zlib, C++17 default); `make -j16` takes about 6 minutes and GEANT4_INSTALL_DATA=OFF avoids dataset downloads.
<!-- /oe-app-note:auto -->
