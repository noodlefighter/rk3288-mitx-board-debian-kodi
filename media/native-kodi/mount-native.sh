#!/bin/bash
set -euo pipefail
bundle=$(cd -- "$(dirname -- "$0")" && pwd)
temp=$(mktemp -d /run/rk3288-native-kodi.XXXXXX)
exit_watcher=
cleanup() {
    if [[ -n $exit_watcher ]]; then
        kill "$exit_watcher" 2>/dev/null || true
    fi
    umount -R "$temp"
    rmdir "$temp"
}
trap cleanup EXIT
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
# LibreELEC's Quit() only records an exit code. Let Debian stop Kodi cleanly
# through the LightDM service conflict when the user selects Exit.
menu=$root/usr/share/kodi/addons/skin.estuary/xml/DialogButtonMenu.xml
grep -Fq '<onclick>Quit()</onclick>' "$menu"
sed -i 's|<onclick>Quit()</onclick>|<onclick>System.Exec(/run/kodi-runtime/exit-to-desktop)</onclick>|' "$menu"
runtime=$root/run/kodi-runtime
# Give Kodi one path for photos copied from the desktop or into its own HOME.
pictures=/home/desktop/pictures
if [[ ! -d "$pictures" ]]; then
    pictures=$bundle/storage/pictures
fi
if [[ -d "$pictures" ]]; then
    mkdir "$runtime/pictures"
    mount --bind "$pictures" "$runtime/pictures"
    mount -o remount,bind,ro "$runtime/pictures"
fi
mkfifo -m 0600 "$runtime/desktop-request"
cat >"$runtime/exit-to-desktop" <<'SH'
#!/bin/sh
printf '%s\n' desktop > /run/kodi-runtime/desktop-request
SH
chmod 0700 "$runtime/exit-to-desktop"
(
    IFS= read -r request < "$runtime/desktop-request"
    [[ $request == desktop ]] && systemctl --no-block start lightdm.service
) &
exit_watcher=$!
python3 - <<'PY'
import fcntl
with open('/dev/tty0','rb') as vt:
    fcntl.ioctl(vt,0x5606,8)
PY
chroot "$root" /usr/bin/env     PATH=/usr/bin:/usr/sbin:/bin:/sbin HOME=/storage USER=root     XDG_RUNTIME_DIR=/run/kodi-runtime SDL_AUDIODRIVER=alsa KODI_AE_SINK=ALSA     KODI_HOME=/usr/share/kodi KODI_BIN_HOME=/usr/lib/kodi     /usr/lib/kodi/kodi.bin --standalone --windowing=gbm
