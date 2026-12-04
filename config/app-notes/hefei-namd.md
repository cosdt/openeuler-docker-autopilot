<!-- oe-app-note:auto:1234604/24.03-lts-sp4 -->
## 自动沉淀：1234604 / 24.03-lts-sp4

## Hefei-NAMD build notes

- `new_version` can be a bare commit SHA (e.g. `1234604`) pointing at a PR ref, not just a tag. Resolve it with `git ls-remote`/`git checkout <sha>` and pin it instead of cloning a moving branch.
- Upstream has **no Dockerfile or build script**; compilation is only the plain Makefiles in `src/namd`, `src/namdK`, `src/dish`. The existing sed patches (comment ifort, enable gfortran, append `-ffree-line-length-none`) remain valid across recent commits.
- Runtime must install **`libgfortran`** in addition to `fftw`; the binaries link `libgfortran.so.5` and will otherwise fail at startup. `fftw-devel` in the builder is not enough because the runtime does not inherit it.
- Full x86_64 build (dnf + pip wheels + three Makefile builds) takes roughly 3 minutes on the runner; `git checkout` of a short SHA works from a full clone.
<!-- /oe-app-note:auto -->
