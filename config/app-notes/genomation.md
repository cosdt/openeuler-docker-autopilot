<!-- oe-app-note:auto:1.46.0/24.03-lts-sp4 -->
## 自动沉淀：1.46.0 / 24.03-lts-sp4

genomation versions track Bioconductor releases: 1.44.0 = BioC 3.23 and 1.46.0 = BioC 3.24, both built against R 4.6 (see bioconductor.org/config.yaml r_ver_for_bioc_ver). Upgrade requires bumping BOTH VERSION and the BiocManager version string; r-base=4.6.2 from conda-forge satisfies BioC 3.24. No dnf/system packages are needed because R and all Bioc deps come from the conda env. Full source install takes ~10 minutes; BiocManager 3.24 + genomation builds all Bioc dependencies from source. Functional test (readGeneric on a 3-record BED -> GRanges) passes under the copied /opt/conda final stage.
<!-- /oe-app-note:auto -->
