#!/bin/bash
set -euo pipefail
module=${1:?Usage: install-module.sh /path/to/snd-soc-wm8960.ko}
release=$(uname -r)
[[ $(id -u) == 0 && $(uname -m) == armv7l ]]
[[ $(modinfo -F vermagic "$module") == "$release "* ]]
target=/lib/modules/$release/updates/snd-soc-wm8960.ko
[[ ! -e $target ]] || { echo "Refusing to overwrite $target" >&2; exit 1; }
install -D -m 0644 "$module" "$target"
depmod -a "$release"
modprobe snd-soc-wm8960
echo WM8960_MODULE_INSTALLED
