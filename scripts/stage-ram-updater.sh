#!/bin/bash
# Run through the board's UART while it still has a normal SD root.
set -euo pipefail
image=${1:?Usage: stage-ram-updater.sh IMAGE BOOT_SHA ORIGINAL_BOOT_SHA ROOT_PARTUUID [--execute]}
new_sha=${2:?Missing maintenance boot SHA256}
old_sha=${3:?Missing original boot SHA256}
expected_root=${4:?Missing expected root PARTUUID}
[[ $(uname -r) == 6.12.122+deb13-armmp ]]
[[ $(findmnt -n -o SOURCE /) == /dev/mmcblk0p2 ]]
[[ $(blkid -s PARTUUID -o value /dev/mmcblk0p2) == "$expected_root" ]]
[[ $(cat /sys/block/mmcblk0/device/type) == SD ]]
[[ $(cat /sys/block/mmcblk0/device/cid) == 035344534130384780d89653ac016279 ]]
[[ $(blockdev --getsize64 /dev/mmcblk0) == 7948206080 ]]
[[ $(stat -c %s "$image") == 33554432 ]]
echo "$new_sha  $image" | sha256sum -c -
for offset in 48 80 112; do
    actual=$(dd if=/dev/mmcblk0 bs=1M skip="$offset" count=32 iflag=direct status=none | sha256sum | cut -d' ' -f1)
    [[ $actual == "$old_sha" ]]
done
[[ ${5:-} == --execute ]] || { echo 'Preflight passed; add --execute to stage maintenance boot'; exit 0; }
backup=/root/hardware-test-backup/ram-stage-$(date +%Y%m%d-%H%M%S)
mkdir -p /root/hardware-test-backup
mkdir "$backup"
dd if=/dev/mmcblk0 of="$backup/original-boot.img" bs=1M skip=48 count=32 iflag=direct status=none
echo "$old_sha  $backup/original-boot.img" | sha256sum -c -
for offset in 112 48 80; do
    dd if="$image" of=/dev/mmcblk0 bs=1M seek="$offset" count=32 conv=notrunc,fsync status=none
    actual=$(dd if=/dev/mmcblk0 bs=1M skip="$offset" count=32 iflag=direct status=none | sha256sum | cut -d' ' -f1)
    [[ $actual == "$new_sha" ]]
done
sync
echo RAM_UPDATER_STAGE_AND_READBACK_PASS
