#!/usr/bin/env bash
# mmdebstrap customize hook; runs only against its temporary chroot.
set -euo pipefail
root=${1:?mmdebstrap target missing}
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
[[ "$root" != / && -f "$root/etc/debian_version" ]] || { echo 'Invalid rootfs target' >&2; exit 1; }
cp -r --no-preserve=ownership "$project/rootfs-overlay/." "$root/"
chmod 0755 "$root/usr/local/sbin/"*
printf '%s\n' rk3288-lab > "$root/etc/hostname"
printf '%s\n' '127.0.0.1 localhost' '127.0.1.1 rk3288-lab' > "$root/etc/hosts"
# fstab is completed with this image's PARTUUID during packaging.
printf '%s\n' '# Filled by pack-sd.py; never point root at eMMC.' > "$root/etc/fstab"
mkdir -p "$root/etc/rk3288" "$root/usr/share/rk3288-build"
printf '%s\n' 'LANG=C.UTF-8' > "$root/etc/default/locale"
: > "$root/etc/machine-id"
rm -f "$root/var/lib/dbus/machine-id" "$root/etc/ssh/ssh_host_"*
chroot "$root" passwd -l root
if ! chroot "$root" id admin >/dev/null 2>&1; then
    chroot "$root" useradd --create-home --shell /bin/bash --groups sudo admin
fi
chroot "$root" passwd -l admin
install -d -m 0755 "$root/etc/sudoers.d"
printf '%s\n' 'admin ALL=(ALL:ALL) NOPASSWD: ALL' > "$root/etc/sudoers.d/20-maintenance-admin"
chmod 0440 "$root/etc/sudoers.d/20-maintenance-admin"
if [[ -n ${BOARD_ADMIN_KEY:-} ]]; then
    [[ -f "$BOARD_ADMIN_KEY" ]] || { echo 'Missing admin public key' >&2; exit 1; }
    install -d -m 0700 "$root/home/admin/.ssh"
    install -m 0600 "$BOARD_ADMIN_KEY" "$root/home/admin/.ssh/authorized_keys"
    chroot "$root" chown -R admin:admin /home/admin/.ssh
fi
if [[ ${BOARD_SERIAL_AUTOLOGIN:-0} == 1 ]]; then
    mkdir -p "$root/etc/systemd/system/serial-getty@ttyS2.service.d"
    printf '%s\n' '[Service]' 'ExecStart=' 'ExecStart=-/sbin/agetty --autologin root --noclear %I 115200 vt100' \
        > "$root/etc/systemd/system/serial-getty@ttyS2.service.d/10-lab-autologin.conf"
fi
# The generic armmp kernel and every boot-critical module must agree.
mapfile -t kernels < <(find "$root/boot" -maxdepth 1 -type f -name 'vmlinuz-*-armmp' -printf '%f\n')
[[ ${#kernels[@]} == 1 ]] || { echo 'Expected exactly one armmp kernel' >&2; exit 1; }
version=${kernels[0]#vmlinuz-}
[[ $version == 6.12.* ]] || { echo "Review DT and config for kernel $version" >&2; exit 1; }
config="$root/boot/config-$version"
: > "$root/etc/initramfs-tools/modules"
# These foundational controllers must exist before module loading in this
# board profile; the supplied armmp package builds them in.
for symbol in CONFIG_PINCTRL_ROCKCHIP CONFIG_GPIO_ROCKCHIP CONFIG_ROCKCHIP_PM_DOMAINS; do
    grep -qx "$symbol=y" "$config" || { echo "Expected built-in $symbol" >&2; exit 1; }
done
while read -r symbol module; do
    [[ -n "$symbol" ]] || continue
    if grep -qx "$symbol=m" "$config"; then
        modinfo -b "$root" -k "$version" "$module" >/dev/null
        printf '%s\n' "$module" >> "$root/etc/initramfs-tools/modules"
    elif ! grep -qx "$symbol=y" "$config"; then
        echo "Missing boot driver $symbol" >&2; exit 1
    fi
done <<'DRIVERS'
CONFIG_MMC mmc_core
CONFIG_MMC_BLOCK mmc_block
CONFIG_MMC_DW dw_mmc
CONFIG_MMC_DW_ROCKCHIP dw_mmc_rockchip
CONFIG_I2C_RK3X i2c_rk3x
CONFIG_MFD_RK8XX_I2C rk8xx_i2c
CONFIG_REGULATOR_RK808 rk808_regulator
CONFIG_REGULATOR_FIXED_VOLTAGE fixed
CONFIG_EXT4_FS ext4
DRIVERS
if [[ ${BOARD_PROFILE:-minimal} == audio || ${BOARD_PROFILE:-minimal} == desktop ]]; then
    module="$project/audio/modules/$version/snd-soc-wm8960.ko"
    (cd "$project/audio/modules/$version" && sha256sum -c SHA256SUMS)
    [[ $(modinfo -F vermagic "$module") == "$version "* ]]
    install -D -m 0644 "$module" "$root/lib/modules/$version/updates/snd-soc-wm8960.ko"
    cp -r --no-preserve=ownership "$project/audio/rootfs-overlay/." "$root/"
    chmod 0755 "$root/usr/local/sbin/rk3288-wm8960-setup"
    cp "$project/audio/MODULE.json" "$root/usr/share/rk3288-build/wm8960-module.json"
    chroot "$root" depmod -a "$version"
    chroot "$root" systemctl enable rk3288-wm8960.service
fi
chroot "$root" update-initramfs -u -k "$version"
chroot "$root" lsinitramfs "/boot/initrd.img-$version" > "$root/usr/share/rk3288-build/initramfs-files.txt"
cp "$root/etc/initramfs-tools/modules" "$root/usr/share/rk3288-build/early-modules.txt"
# shellcheck disable=SC2016 # dpkg-query expands its own format placeholders.
chroot "$root" dpkg-query -W '-f=${Package}\t${Version}\t${Architecture}\n' > "$root/usr/share/rk3288-build/packages.tsv"
printf '%s\n' "$version" > "$root/usr/share/rk3288-build/kernel-release"
cp "$project/config/board.json" "$root/usr/share/rk3288-build/board.json"
cp "$project/config/board.json" "$root/etc/rk3288/board.json"
ln -snf /run/systemd/resolve/stub-resolv.conf "$root/etc/resolv.conf"
chroot "$root" systemctl enable systemd-networkd.service systemd-timesyncd.service systemd-resolved.service \
    ssh.service rk3288-firstboot.service serial-getty@ttyS2.service
# Desktop is a local lab session under an unprivileged user. Maintenance
# remains the separate admin account and/or explicitly enabled UART login.
if [[ ${BOARD_PROFILE:-minimal} == desktop ]]; then
    chroot "$root" useradd --create-home --shell /bin/bash --groups audio,video,render,plugdev desktop
    chroot "$root" passwd -l desktop
    cp -r --no-preserve=ownership "$project/desktop/rootfs-overlay/." "$root/"
    chroot "$root" chown -R desktop:desktop /home/desktop
    chroot "$root" systemctl enable lightdm.service
    chroot "$root" systemctl set-default graphical.target
    printf '%s\n' 'zh_CN.UTF-8 UTF-8' > "$root/etc/locale.gen"
    chroot "$root" locale-gen
    printf '%s\n' 'LANG=zh_CN.UTF-8' > "$root/etc/default/locale"
elif [[ -e "$root/usr/sbin/lightdm" ]]; then
    chroot "$root" systemctl disable lightdm.service
fi


# Final system uses normal official HTTPS sources, independent of build relay.
printf '%s\n' 'deb https://deb.debian.org/debian trixie main' 'deb https://deb.debian.org/debian trixie-updates main' 'deb https://security.debian.org/debian-security trixie-security main' > "$root/etc/apt/sources.list"

# Build-only APT options must not survive into the device image.
rm -f "$root/etc/apt/apt.conf.d/99mmdebstrap"
