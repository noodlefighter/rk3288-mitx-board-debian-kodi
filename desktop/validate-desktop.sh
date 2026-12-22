#!/bin/bash
set -euo pipefail
echo DESKTOP_SYSTEM_VALIDATION
uname -a
cat /proc/sys/kernel/random/boot_id
tr '\0' '\n' < /proc/device-tree/model
findmnt /
blkid /dev/mmcblk0p2
cat /sys/block/mmcblk0/device/type /sys/block/mmcblk0/device/cid
tr '\0' '\n' < /proc/device-tree/mmc@ff0f0000/status
systemctl is-active lightdm.service rk3288-wm8960.service
systemctl show lightdm.service rk3288-wm8960.service -p ActiveState -p SubState -p ExecMainStatus
loginctl list-sessions --no-pager
for attempt in {1..60}; do
    if pgrep -u desktop -x lxsession >/dev/null && pgrep -u desktop -x lxpanel >/dev/null; then break; fi
    sleep 1
done
for process in lxsession openbox lxpanel pcmanfm; do pgrep -a -u desktop -x "$process"; done
desktop_uid=$(id -u desktop)
session_pid=$(pgrep -u desktop -x lxsession | head -n 1)
dbus_address=$(tr '\0' '\n' < "/proc/$session_pid/environ" | sed -n 's/^DBUS_SESSION_BUS_ADDRESS=//p')
display=$(tr '\0' '\n' < "/proc/$session_pid/environ" | sed -n 's/^DISPLAY=//p')
authority=$(tr '\0' '\n' < "/proc/$session_pid/environ" | sed -n 's/^XAUTHORITY=//p')
[[ -n $display ]] || display=:0
[[ -n $authority ]] || authority=/home/desktop/.Xauthority
cd /home/desktop
xrun() {
    runuser -u desktop -- env DISPLAY="$display" XAUTHORITY="$authority" \
        XDG_RUNTIME_DIR="/run/user/$desktop_uid" DBUS_SESSION_BUS_ADDRESS="$dbus_address" "$@"
}
echo X_DISPLAY
xrun xdpyinfo | sed -n '1,25p'
xrun xrandr --current
xrun xprop -root _NET_SUPPORTING_WM_CHECK _NET_CLIENT_LIST
echo DESKTOP_APPLICATIONS
xrun lxterminal --geometry=70x14 >/tmp/lxde-terminal.log 2>&1 &
xrun pcmanfm /home/desktop >/tmp/lxde-filemanager.log 2>&1 &
xrun mousepad >/tmp/lxde-editor.log 2>&1 &
sleep 6
for process in lxterminal pcmanfm mousepad; do pgrep -a -u desktop -x "$process"; done
xrun xprop -root _NET_CLIENT_LIST
xrun scrot /tmp/desktop-screen.png
signature=$(od -An -tx1 -N8 /tmp/desktop-screen.png | tr -d ' \n')
[[ $signature == 89504e470d0a1a0a ]]
echo "DESKTOP_SCREENSHOT_PNG_BYTES=$(stat -c %s /tmp/desktop-screen.png)"
sha256sum /tmp/desktop-screen.png
echo AUDIO_CARD
cat /proc/asound/cards /proc/asound/pcm
echo NETWORK_AND_DISPLAY
ip -br addr show eth0
ethtool eth0 | grep -E 'Speed|Duplex|Link detected'
cat /sys/class/drm/card*-HDMI-A-1/status /sys/class/drm/card*-HDMI-A-1/enabled
ping -c 3 -W 1 192.168.201.248
echo HEALTH
systemctl --failed --no-pager
free -m
df -h /
cat /sys/kernel/debug/devices_deferred
echo DESKTOP_APPLICATIONS_AND_SCREENSHOT_PASS
