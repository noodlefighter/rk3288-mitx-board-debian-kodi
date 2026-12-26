#!/usr/bin/env bash
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
build=$project/build/hevc-kodi
kernel=7.3.4+deb13-armmp
if [[ ${1:-} != --container ]]; then
    docker run --rm --network none -v "$project:/work" \
        -e "MEDIA_UID=$(id -u)" -e "MEDIA_GID=$(id -g)" \
        rk3288-debian-builder:trixie /work/media/finalize-rootfs.sh --container "$@"
    exit
fi
shift
profile=media
case ${1:-} in
    '') ;;
    --main10) profile=media-main10 ;;
    *) echo 'Usage: finalize-rootfs.sh [--main10]' >&2; exit 2 ;;
esac
stage=$build/rootfs
module=$build/wm8960/snd-soc-wm8960.ko
hantro=$build/hantro/hantro-vpu.ko
[[ -f "$build/apt-complete" && -f "$build/kernel-complete" ]]
[[ $(modinfo -F vermagic "$module") == "$kernel "* ]]
[[ $(modinfo -F vermagic "$hantro") == "$kernel "* ]]
out=$build/rootfs-$profile.tar
[[ ! -e "$out" ]]
install -D -m 0644 "$module" "$stage/usr/lib/modules/$kernel/updates/snd-soc-wm8960.ko"
install -m 0644 "$hantro" "$stage/usr/lib/modules/$kernel/updates/hantro-vpu.ko"
install -D -m 0644 "$project/audio/rootfs-overlay/etc/asound.conf" "$stage/etc/asound.conf"
overlay=$project/media/rootfs-overlay
install -m 0755 "$overlay/usr/local/bin/rk3288-video-player" "$stage/usr/local/bin/"
install -D -m 0644 "$overlay/home/desktop/.kodi/userdata/playercorefactory.xml" \
    "$stage/home/desktop/.kodi/userdata/playercorefactory.xml"
if [[ $profile == media-main10 ]]; then
    destination=$stage/usr/local/lib/rk3288-media
    install -D -m 0644 "$build/main10/rk3288_nv15.py" "$destination/rk3288_nv15.py"
    install -D -m 0755 "$build/main10/librk3288-nv15.so" "$destination/librk3288-nv15.so"
    install -D -m 0755 "$build/main10/gstreamer-1.0/libgstv4l2codecs.so" \
        "$destination/gstreamer-1.0/libgstv4l2codecs.so"
fi
chroot "$stage" chown -R desktop:desktop /home/desktop/.kodi
sed -i '/^# Stage 2 baseline:/d; /Option "AccelMethod" "none"/d' "$stage/etc/X11/xorg.conf.d/20-rk3288.conf"
ln -sfn /run/systemd/resolve/stub-resolv.conf "$stage/etc/resolv.conf"

metadata=$stage/usr/share/rk3288-build
printf '%s\n' "$kernel" >"$metadata/kernel-release"
printf '{"kernel_release":"%s","source_tag":"v%s","module_sha256":"%s"}\n' \
    "$kernel" "${kernel%%+*}" "$(sha256sum "$module" | cut -d' ' -f1)" >"$metadata/wm8960-module.json"
cp "$stage/etc/initramfs-tools/modules" "$metadata/early-modules.txt"
install -m 0644 "$stage/usr/lib/modules/$kernel/config" "$stage/boot/config-$kernel"
chroot "$stage" depmod "$kernel"
grep -q '^updates/hantro-vpu.ko:' "$stage/usr/lib/modules/$kernel/modules.dep"
if [[ -f "$stage/boot/initrd.img-$kernel" ]]; then
    chroot "$stage" update-initramfs -u -k "$kernel"
else
    chroot "$stage" update-initramfs -c -k "$kernel"
fi
chroot "$stage" lsinitramfs "/boot/initrd.img-$kernel" >"$metadata/initramfs-files.txt"
grep 'dw_mmc-rockchip' "$metadata/initramfs-files.txt"
grep 'rk808-regulator' "$metadata/initramfs-files.txt"
chroot "$stage" dpkg-query -W '-f=${Package}\t${Version}\t${Architecture}\n' >"$metadata/packages.tsv"
chroot "$stage" dpkg-query -W kodi gstreamer1.0-plugins-bad gstreamer1.0-gl
: >"$stage/etc/machine-id"
# Exclude the transient package mirror and logs from the reusable image.
excludes=()
if [[ $profile == media ]]; then
    excludes+=(--exclude=./usr/local/lib/rk3288-media)
fi
tar --numeric-owner --exclude='./run/*' --exclude='./tmp/*' --exclude='./var/lib/apt/lists/*' \
    --exclude='./var/log/*' "${excludes[@]}" -C "$stage" -cpf "$out.partial" .
mv -- "$out.partial" "$out"
python3 "$project/scripts/rootfs-manifest.py" "$out" "$profile" 1
chown "$MEDIA_UID:$MEDIA_GID" "$out" "$out.json"
