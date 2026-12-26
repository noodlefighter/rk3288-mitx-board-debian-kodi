#!/bin/bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source=$(realpath -- "${1:?Pass Linux v7.3.4 drivers/media/platform/verisilicon}")
headers=$(realpath -- "${2:?Pass the Debian 7.3.4+deb13-armmp kernel headers}")
output=$(realpath -m -- "${3:?Pass an output directory}")
cross=${CROSS_COMPILE:-arm-linux-gnueabihf-}
[[ $(<"$headers/include/generated/utsrelease.h") == '#define UTS_RELEASE "7.3.4+deb13-armmp"' ]]
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
cp "$source"/{Makefile,*.c,*.h} "$work/"
patch -d "$work" -p1 --fuzz=0 <"$here/h264-zero-iova.patch"
make -C "$headers" M="$work" ARCH=arm CROSS_COMPILE="$cross" CC="${cross}gcc" modules
mkdir -p "$output"
"${cross}strip" --strip-debug -o "$output/hantro-vpu.ko" "$work/hantro-vpu.ko"
