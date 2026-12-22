#!/usr/bin/env bash
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
base=$project/build/rootfs-desktop-usbfix.tar
build=$project/build/hevc-kodi
kernel=7.3.4+deb13-armmp
if [[ ${1:-} != --container ]]; then
    packages=$(realpath -- "${1:?Pass the directory containing the verified Debian kernel packages}")
    docker run --rm --network host -v "$project:/work" -v "$packages:/kernel-packages:ro" \
        -e "MEDIA_UID=$(id -u)" -e "MEDIA_GID=$(id -g)" -e APT_PROXY \
        rk3288-debian-builder:trixie /work/media/build-rootfs.sh --container
    exit
fi

stage=$build/rootfs
install -d "$build"
if [[ ! -e "$stage/etc/debian_version" ]]; then
    mkdir "$stage"
    tar -xf "$base" -C "$stage"
fi
if [[ ! -f "$build/apt-complete" ]]; then
    cp --remove-destination /etc/resolv.conf "$stage/etc/resolv.conf"
    trap 'ln -sfn /run/systemd/resolve/stub-resolv.conf "$stage/etc/resolv.conf"' EXIT
    install -d "$stage/run/media-build"
    cat >"$stage/run/media-build/sources.list" <<'APT'
deb http://deb.debian.org/debian trixie main
deb http://deb.debian.org/debian trixie-updates main
deb http://security.debian.org/debian-security trixie-security main
APT
    options=(-o Dir::Etc::sourcelist=/run/media-build/sources.list -o Dir::Etc::sourceparts=- -o Acquire::Languages=none -o Acquire::Retries=2 -o Acquire::http::Timeout=25)
    if [[ -n ${APT_PROXY:-} ]]; then
        options+=(-o "Acquire::http::Proxy=$APT_PROXY")
    fi
    if [[ ! -f "$build/apt-index-complete" ]]; then
        chroot "$stage" apt-get "${options[@]}" update
        touch "$build/apt-index-complete"
    fi
    if [[ -d "$build/media-debs" ]]; then
        for package in "$build"/media-debs/*.deb; do
            install -m 0644 "$package" "$stage/var/cache/apt/archives/"
        done
    fi
    mapfile -t packages <"$project/media/packages.txt"
    chroot "$stage" apt-get "${options[@]}" -y --no-install-recommends install "${packages[@]}"
    chroot "$stage" apt-get clean
    touch "$build/apt-complete"
fi

if [[ ! -f "$build/kernel-complete" ]]; then
    install -d "$stage/run/media-build"
    cp /kernel-packages/linux-{base,binary,modules}-"$kernel"_*.deb "$stage/run/media-build/"
    packages=()
    for name in base binary modules; do
        for package in "$stage"/run/media-build/linux-"$name"-"$kernel"_*.deb; do
            packages+=("/run/media-build/${package##*/}")
        done
    done
    chroot "$stage" dpkg -i "${packages[@]}"
    rm -- "$stage"/run/media-build/linux-*.deb
    touch "$build/kernel-complete"
fi
printf 'Media packages and kernel are staged at %s\n' "$stage"
