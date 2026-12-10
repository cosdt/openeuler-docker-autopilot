<!-- oe-app-note:auto:3.2.1/24.03-lts-sp4 -->
## 自动沉淀：3.2.1 / 24.03-lts-sp4

## deepmd-kit wheel install notes

- The PyPI `deepmd-kit` wheel is `py37-none-manylinux...` (ABI3/stable-ABI, requires Python >=3.10); `pip install deepmd-kit==<ver>` yields prebuilt x86_64/aarch64 manylinux wheels, so no compilation toolchain is needed (install_mode = binary).
- Do not install plain `torch==2.11.0` from PyPI on aarch64: its aarch64 wheel declares `nvidia-cudnn-cu13` and other CUDA deps that have no aarch64 wheels, so resolution fails. Use the official CPU index instead: `--index-url https://download.pytorch.org/whl/cpu` with `torch==2.11.0+cpu` (matches the version pinned in upstream `pyproject.toml`).
- `import deepmd.pt` requires the `mpich` distribution metadata (`deepmd/pt/cxx_op.py` looks up libmpi via `importlib.metadata.files("mpich")`). Install pip `mpich` (aarch64 manylinux wheel available) or the torch backend import fails with `PackageNotFoundError: mpich`. A few missing `libcudart.so.12` warnings on CPU-only images are harmless.
- `dnf install python3 python3-pip` on this base can take ~20-25 min on a cold cache due to slow openEuler mirror metadata; this is environmental, not a package/network-config issue. Pip layer is ~40 s.
- All deepmd-kit 3.2.1 runtime deps (numpy, scipy, h5py, lmdb, ml_dtypes, msgpack, pyyaml, pandas, ...) have manylinux aarch64 wheels, so the same Dockerfile is dual-arch safe.
<!-- /oe-app-note:auto -->
