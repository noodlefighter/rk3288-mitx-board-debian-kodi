#!/bin/bash
# Build the unchanged upstream codec against the running Debian ARM kernel.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
release=$(uname -r)
[[ $(uname -m) == armv7l ]] || { echo 'Run on the ARM board with matching kernel headers' >&2; exit 1; }
[[ $release == 6.12.122+deb13-armmp ]] || { echo "Review source version for kernel $release" >&2; exit 1; }
headers=/lib/modules/$release/build
(cd "$here/sources" && sha256sum -c SHA256SUMS)
[[ -f $headers/Module.symvers && -f $headers/include/generated/autoconf.h ]]
[[ $(make -s -C "$headers" kernelrelease) == "$release" ]]
build=${1:-"$here/build-$release"}
[[ ! -e $build ]] || { echo "Refusing to overwrite $build" >&2; exit 1; }
mkdir -p -- "$build"
cp "$here/sources/"{Kbuild,wm8960.c,wm8960.h} "$build/"
make -C "$headers" M="$(realpath "$build")" modules
modinfo "$build/snd-soc-wm8960.ko"
sha256sum "$build/snd-soc-wm8960.ko"
echo 'Build complete; install with install-module.sh. No module-policy overrides are used.'
