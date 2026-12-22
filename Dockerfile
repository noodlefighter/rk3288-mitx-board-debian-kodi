FROM debian:trixie-slim@sha256:353279db7fe205451ab3aaf24621c31ce51c344b72fc8a1e9e8003dc03833747
ENV DEBIAN_FRONTEND=noninteractive
ARG APT_PROXY=DIRECT
RUN apt-get -o Acquire::http::Proxy="$APT_PROXY" -o Acquire::Retries=2 -o Acquire::http::Timeout=120 update --error-on=any && apt-get -o Acquire::http::Proxy="$APT_PROXY" -o Acquire::Retries=2 -o Acquire::http::Timeout=120 install -y --no-install-recommends \
    mmdebstrap arch-test qemu-user-static ca-certificates debian-archive-keyring \
    python3 rsync fakeroot cpio kmod xz-utils zstd e2fsprogs \
    initramfs-tools-core shellcheck && rm -rf /var/lib/apt/lists/*
RUN apt-get -o Acquire::http::Proxy="$APT_PROXY" -o Acquire::Languages=none -o Acquire::Retries=2 update --error-on=any && \
    apt-get -o Acquire::http::Proxy="$APT_PROXY" -o Acquire::Retries=2 install -y --no-install-recommends squashfs-tools && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /work
