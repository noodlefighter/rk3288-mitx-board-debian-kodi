#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
for tool in python3 cpp dtc fdtget gcc mke2fs debugfs mkfs.vfat mcopy; do
    command -v "$tool" >/dev/null || { echo "Missing host dependency: $tool" >&2; exit 1; }
done
python3 "$root/scripts/prepare-sources.py"
python3 "$root/scripts/prepare-bootloader.py"
"$root/scripts/build-dtb.sh"
echo 'Preparation complete. DTBs and boot components are candidates, not board-verified releases.'
