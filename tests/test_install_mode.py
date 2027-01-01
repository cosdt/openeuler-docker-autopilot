import pytest


def test_detects_binary_prebuilt_installers():
    from scripts.lib.install_mode import detect_install_mode

    cuda = (
        "ARG BASE=openeuler/openeuler:24.03-lts\n"
        "FROM $BASE\n"
        "RUN yum install -y wget gcc g++ && \\\n"
        "    wget $CUDA_TOOLKIT_URL -O /tmp/cuda.run && \\\n"
        "    bash /tmp/cuda.run --silent --toolkit\n"
    )
    karma = (
        "FROM $BASE\n"
        "RUN curl -fSL --output karma.tar.gz "
        "https://github.com/prymitive/karma/releases/download/v${VERSION}/karma-linux-${TARGETARCH}.tar.gz && \\\n"
        "    tar -zxvf karma.tar.gz -C /usr/bin/\n"
    )
    grafana = (
        "FROM $BASE\n"
        "RUN yum install -y "
        "https://dl.grafana.com/enterprise/release/grafana-enterprise-1.x86_64.rpm\n"
    )
    leveldb = (
        "FROM $BASE\n"
        "RUN dnf install -y leveldb leveldb-devel gcc-c++ && dnf clean all\n"
    )
    catj = "FROM $BASE\nRUN npm install -g catj@${VERSION}\n"

    for dockerfile in (cuda, karma, grafana, leveldb, catj):
        assert detect_install_mode(dockerfile) == "binary"


def test_source_build_wins_when_dependencies_and_wget_are_present():
    from scripts.lib.install_mode import detect_install_mode

    redis = (
        "FROM $BASE\n"
        "RUN yum -y install findutils wget gcc make glibc-devel g++;\n"
        "RUN wget -O redis.tar.gz https://github.com/redis/redis/archive/refs/tags/8.0.0.tar.gz && \\\n"
        "    tar -vxzf redis.tar.gz -C /redis --strip-components=1 && \\\n"
        "    make -C /redis -j$(nproc) && make PREFIX=/usr/local install\n"
    )
    cmake = (
        "FROM $BASE\n"
        "RUN dnf install -y cmake gcc-c++ && \\\n"
        "    cmake -S . -B build && cmake --build build\n"
    )
    pip_source = (
        "FROM $BASE\n"
        "RUN python3 -m pip install --no-build-isolation .\n"
    )

    assert detect_install_mode(redis) == "source"
    assert detect_install_mode(cmake) == "source"
    assert detect_install_mode(pip_source) == "source"


def test_unknown_or_copy_only_dockerfile_defaults_to_source():
    from scripts.lib.install_mode import detect_install_mode

    assert detect_install_mode("FROM openeuler/openeuler:24.03-lts-sp5\n") == "source"
    assert (
        detect_install_mode(
            "FROM $BASE\nCOPY entrypoint.sh /entrypoint.sh\n"
        )
        == "source"
    )
