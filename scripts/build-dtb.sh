#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source_dir=${1:-"$root/cache/linux-dt"}
output_dir=${2:-"$root/build/dtb"}
[[ -f "$source_dir/sources.json" ]] || { echo "Run scripts/prepare-sources.py first" >&2; exit 1; }
mkdir -p -- "$output_dir"
profiles=(rk3288-7288mb rk3288-7288mb-hdmi rk3288-7288mb-desktop rk3288-7288mb-audio rk3288-7288mb-lxde)
if grep -q 'rockchip,rk3288-vdec' "$source_dir/arch/arm/boot/dts/rockchip/rk3288.dtsi"; then
    profiles+=(rk3288-7288mb-media)
fi
for profile in "${profiles[@]}"; do
    cpp -nostdinc -undef -D__DTS__ -x assembler-with-cpp \
        -I "$root/board" -I "$source_dir/include" \
        -I "$source_dir/arch/arm/boot/dts/rockchip" \
        "$root/board/$profile.dts" > "$output_dir/$profile.pp.dts"
    dtc -I dts -O dtb -o "$output_dir/$profile.dtb" "$output_dir/$profile.pp.dts" \
        2> "$output_dir/$profile.dtc.log"
done
python3 "$root/scripts/check-dtb.py" "$output_dir" "$source_dir/sources.json" "${profiles[@]}"
