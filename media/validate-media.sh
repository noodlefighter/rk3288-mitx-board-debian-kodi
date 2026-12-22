#!/bin/bash
# Run on the board after booting the media image, using a local sample directory.
set -uo pipefail
export LC_ALL=C
sample_dir=${1:?Pass the sample directory}
session=(runuser -u desktop -- env DISPLAY=:0 XAUTHORITY=/home/desktop/.Xauthority
    XDG_RUNTIME_DIR=/run/user/1001 GST_GL_PLATFORM=egl GST_GL_API=gles2 GST_GL_WINDOW=x11)
cd "$sample_dir" || exit 1

printf '%s\n' '=== Platform ==='
uname -r
tr '\0' '\n' </proc/device-tree/model
findmnt -n -o SOURCE /
lsblk -o NAME,SIZE,TYPE,MOUNTPOINTS
systemctl is-active lightdm rk3288-wm8960
cat /proc/asound/cards
v4l2-ctl --list-devices
ls -l /sys/bus/platform/devices/ff9c0000.video-codec/driver
for hardware in v4l2slh264dec v4l2slh265dec; do
    "${session[@]}" gst-inspect-1.0 "$hardware" | sed -n '1,15p'
    printf 'gst-inspect %s exit: %s\n' "$hardware" "${PIPESTATUS[0]}"
done
"${session[@]}" kodi --version

irq() {
    awk -v dev="$1" 'index($0,dev) { count+=$2+$3+$4+$5; found=1 } END {if (found) print count; else print "missing"}' /proc/interrupts
}

play() {
    local file=$1 parse=$2 decoder=$3 sink=$4 sync=$5 dev=$6
    local before after process wrapper result
    local log="${file%.mp4}-$sink.log"
    before=$(irq "$dev")
    printf '\n=== %s with %s and %s (VPU before %s) ===\n' "$file" "$decoder" "$sink" "$before"
    timeout 25 "${session[@]}" gst-launch-1.0 -v filesrc "location=$PWD/$file" '!' qtdemux '!' "$parse" \
        '!' "$decoder" '!' fpsdisplaysink text-overlay=false "video-sink=$sink" "sync=$sync" >"$log" 2>&1 &
    wrapper=$!
    sleep 2
    if [[ $sink == glimagesink ]]; then
        process=$(pgrep -n -u desktop -x gst-launch-1.0) || true
        if [[ -n $process ]]; then
            ls -l "/proc/$process/fd" 2>/dev/null | grep -E '/dev/(video|media|dri)' || true
            "${session[@]}" scrot -o "$PWD/screens/${file%.mp4}-$sink.png" || true
        fi
    fi
    wait "$wrapper"
    result=$?
    after=$(irq "$dev")
    grep -E 'ERROR|WARNING|Got EOS|Execution ended|last-message = rendered' "$log" | tail -21
    printf 'Exit=%s VPU before=%s after=%s\n' "$result" "$before" "$after"
    [[ "$result" == 0 && "$before" != missing && "$after" != missing ]] && (( after > before ))
}

status=0
if ! play h265-aac.mp4 h265parse v4l2slh265dec glimagesink true ff9c0000.video-codec; then
    status=1
    play h265-aac.mp4 h265parse v4l2slh265dec fakesink false ff9c0000.video-codec || true
fi
play h264.mp4 h264parse v4l2slh264dec glimagesink true ff9a0000.video-codec || status=1
play h265-main10.mp4 h265parse v4l2slh265dec glimagesink true ff9c0000.video-codec ||
    play h265-main10.mp4 h265parse v4l2slh265dec fakesink false ff9c0000.video-codec || status=1
play h265-4k.mp4 h265parse v4l2slh265dec glimagesink true ff9c0000.video-codec ||
    play h265-4k.mp4 h265parse v4l2slh265dec fakesink false ff9c0000.video-codec || status=1
dmesg | grep -Ei 'rkvdec|ff9c[04]|iommu.*fault|decoder.*timeout|ff9a0000' | tail -28
exit "$status"
