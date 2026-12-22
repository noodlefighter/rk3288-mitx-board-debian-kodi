#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source=$(realpath -- "${1:?Pass the unmodified GStreamer 1.26.2 v4l2codecs source directory}")
codec_headers=$(realpath -- "${2:?Pass the GStreamer 1.26.2 directory containing gst/codecs}")
sdk=$(realpath -- "${3:?Pass the extracted Debian armhf development packages}")/usr
runtime=$(realpath -- "${4:?Pass the Debian armhf media rootfs}")/usr/lib/arm-linux-gnueabihf
output=$(realpath -m -- "${5:?Pass an output directory}")
host=${CROSS_COMPILE:-arm-linux-gnueabihf-}
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
cp -r -- "$source/." "$work/"
patch -d "$work" -p1 <"$here/h265-bottom-right-crop.patch"
patch -d "$work" -p1 <"$here/h265-nv15-crop.patch"
patch -d "$work" -p1 <"$here/h264-capture-and-fields.patch"
mkdir -p "$output/gstreamer-1.0"

"${host}gcc" -shared -fPIC -O2 -Wall -DHAVE_MAKEDEV_IN_SYSMACROS=1 \
    '-DVERSION="1.26.2"' '-DPACKAGE="gst-plugins-bad"' \
    '-DGST_PACKAGE_NAME="GStreamer Bad Plug-ins"' '-DGST_PACKAGE_ORIGIN="https://gstreamer.freedesktop.org/"' \
    -I"$work" -I"$codec_headers" -I"$sdk/include/gstreamer-1.0" -I"$sdk/include/glib-2.0" \
    -I"$sdk/lib/arm-linux-gnueabihf/glib-2.0/include" -I"$sdk/include/gudev-1.0" \
    "$work"/*.c -L"$runtime" -Wl,-rpath-link,"$runtime" -Wl,--no-undefined \
    -l:libgstcodecs-1.0.so.0 -l:libgstcodecparsers-1.0.so.0 -l:libgstpbutils-1.0.so.0 \
    -l:libgstvideo-1.0.so.0 -l:libgstallocators-1.0.so.0 -l:libgstbase-1.0.so.0 \
    -l:libgstreamer-1.0.so.0 -l:libgudev-1.0.so.0 -l:libgobject-2.0.so.0 -l:libglib-2.0.so.0 \
    -o "$output/gstreamer-1.0/libgstv4l2codecs.so"
"${host}gcc" -shared -fPIC -O2 -Wall -Wextra -I"$sdk/include" "$here/nv15-renderer.c" \
    -L"$runtime" -Wl,-rpath-link,"$runtime" -Wl,--no-undefined \
    -l:libEGL.so.1 -l:libGLESv2.so.2 -l:libX11.so.6 -o "$output/librk3288-nv15.so"
install -m 0644 "$here/rk3288_nv15.py" "$output/"
