#!/bin/bash
# Silent playback + capture/DMA test. Does not claim analog loopback success.
set -euo pipefail
device=hw:RK3288WM8960,0
work=$(mktemp -d /tmp/wm8960-pcm.XXXXXX)
play_pid='' capture_pid=''
cleanup() {
    [[ -z $play_pid ]] || kill "$play_pid" 2>/dev/null || true
    [[ -z $capture_pid ]] || kill "$capture_pid" 2>/dev/null || true
    rm -rf -- "$work"
}
trap cleanup EXIT
echo 'WM8960 PCM TEST: 48000 Hz, S16_LE, 2 channels; no analog loopback assertion'
aplay -l
arecord -l
aplay -q -D "$device" -t raw -f S16_LE -r 48000 -c 2 -d 3 /dev/zero > "$work/play-only.log" 2>&1
echo PLAYBACK_ONLY_PASS
arecord -q -D "$device" -t raw -f S16_LE -r 48000 -c 2 -d 3 /dev/null > "$work/capture-only.log" 2>&1
echo CAPTURE_ONLY_PASS
arecord -q -D "$device" -t raw -f S16_LE -r 48000 -c 2 -d 8 "$work/capture.raw" > "$work/capture.log" 2>&1 &
capture_pid=$!
aplay -q -D "$device" -t raw -f S16_LE -r 48000 -c 2 -d 8 /dev/zero > "$work/play.log" 2>&1 &
play_pid=$!
sleep 2
echo 'DUPLEX STATUS FIRST'
cat /proc/asound/card*/pcm*/sub0/{status,hw_params}
echo 'ACTIVE AUDIO CLOCKS'
grep -E 'i2s_(src|frac|pre)|sclk_i2s0|i2s0_clkout' /sys/kernel/debug/clk/clk_summary
echo 'ACTIVE DAPM'
find /sys/kernel/debug/asoc -path '*/dapm/*' -type f -exec sh -c 'echo "$1"; cat "$1"' sh '{}' \;
dapm=/sys/kernel/debug/asoc/RK3288-WM8960/wm8960.2-001a/dapm
for widget in HP_L HP_R 'Left ADC' 'Right ADC' MICB; do
    grep -q "^$widget: On " "$dapm/$widget"
done
for widget in 'Left Speaker Output' 'Right Speaker Output'; do
    grep -q "^$widget: Off " "$dapm/$widget"
done
echo HP_ADC_ON_SPEAKER_OFF_PASS
sleep 1
echo 'DUPLEX STATUS SECOND'
cat /proc/asound/card*/pcm*/sub0/status
wait "$play_pid"; play_pid=
wait "$capture_pid"; capture_pid=
cat "$work/"*.log
for log in "$work/"*.log; do [[ ! -s $log ]] || { echo "Unexpected PCM diagnostic: $log"; exit 1; }; done
bytes=$(stat -c %s "$work/capture.raw")
echo "CAPTURE_BYTES=$bytes"
[[ $bytes == 1536000 ]]
od -An -v -t d2 -w4 "$work/capture.raw" | awk '
{n++; for(i=1;i<=2;i++){v=$i; sum[i]+=v; sq[i]+=v*v; a=(v<0?-v:v); if(a>peak[i])peak[i]=a; if(v!=0)nz[i]++}}
END {for(i=1;i<=2;i++)printf "CAPTURE channel=%d frames=%d mean=%.3f rms=%.3f peak=%d nonzero=%d\n",i,n,sum[i]/n,sqrt(sq[i]/n),peak[i],nz[i]}'
echo FULL_DUPLEX_PCM_PASS
echo 'Short capture discarded; analog HP/MIC signal quality and channel mapping await a physical loopback.'
