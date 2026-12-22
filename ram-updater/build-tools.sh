#!/bin/bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source_dir="$root/../sd-rescue/sources"
work=${1:-"$root/build/ram-updater-tools"}
[[ ! -e $work ]] || { echo "Refusing to overwrite $work" >&2; exit 1; }
(cd "$source_dir" && echo 'ea5494846c51d946e5e801d1c099b438f683af8147e0be24ca4001073143110f  busybox-1.36.1.tar.gz' | sha256sum -c -)
mkdir -p "$work/busybox"
tar -xzf "$source_dir/busybox-1.36.1.tar.gz" -C "$work/busybox" --strip-components=1
cp "$root/ram-updater/configs/busybox.config" "$work/busybox/.config"
make -C "$work/busybox" oldconfig < /dev/null
grep -qx 'CONFIG_DEFAULT_MODULES_DIR="/lib/modules"' "$work/busybox/.config"
grep -qx 'CONFIG_DEFAULT_DEPMOD_FILE="modules.dep"' "$work/busybox/.config"
make -C "$work/busybox" -j4
zstd_binary="$root/../sd-rescue/build/initramfs-root-v4/usr/bin/zstd"
echo "8026ed47412e540b3b100e7a57f7479dd0a2178e2e00c9d98900df0c5df3177e  $zstd_binary" | sha256sum -c -
cp "$zstd_binary" "$work/zstd"
sha256sum "$work/busybox/busybox" "$work/zstd"
echo 'Use these binaries with scripts/build-ram-updater.py and a verified original boot-slot backup.'
