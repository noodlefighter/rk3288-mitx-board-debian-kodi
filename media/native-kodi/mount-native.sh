#!/bin/bash
set -euo pipefail
bundle=$(cd -- "$(dirname -- "$0")" && pwd)
temp=$(mktemp -d /run/rk3288-native-kodi.XXXXXX)
trap 'umount -R "$temp"; rmdir "$temp"' EXIT
mount -t tmpfs -o mode=0755,size=128m tmpfs "$temp"
mkdir -p "$temp"/{system,root,work,upper}
mount -t squashfs -o ro,loop "$bundle/SYSTEM" "$temp/system"
root=$temp/root
lowerdir=$temp/system
if [[ -d "$bundle/overlay" ]]; then
    lowerdir=$bundle/overlay:$lowerdir
fi
mount -t overlay overlay -o "lowerdir=$lowerdir,upperdir=$temp/upper,workdir=$temp/work" "$root"
mkdir -p "$root"/{dev,proc,sys,storage,run}
mount --rbind /dev "$root/dev"
mount --bind /proc "$root/proc"
mount --rbind /sys "$root/sys"
mount --bind "$bundle/storage" "$root/storage"
mkdir -p "$root/run"/{udev,libreelec,kodi-runtime}
chmod 0700 "$root/run/kodi-runtime"
mount --bind /run/udev "$root/run/udev"
cp -L /etc/resolv.conf "$root/run/libreelec/resolv.conf"
cp -L /etc/hosts "$root/run/libreelec/hosts"
cp -L /etc/ssl/certs/ca-certificates.crt "$root/run/libreelec/cacert.pem"
python3 - <<'PY'
import fcntl
with open('/dev/tty0','rb') as vt:
    fcntl.ioctl(vt,0x5606,8)
PY
chroot "$root" /usr/bin/env     PATH=/usr/bin:/usr/sbin:/bin:/sbin HOME=/storage USER=root     XDG_RUNTIME_DIR=/run/kodi-runtime SDL_AUDIODRIVER=alsa KODI_AE_SINK=ALSA     KODI_HOME=/usr/share/kodi KODI_BIN_HOME=/usr/lib/kodi     /usr/lib/kodi/kodi.bin --standalone --windowing=gbm
