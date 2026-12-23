#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project=$(cd "$here/../.." && pwd)
base="$project/build/hevc-kodi/rootfs-media-main10.tar"
output="$project/build/hevc-kodi/rootfs-native-kodi.tar"

if [[ ${1:-} != --container ]]; then
    system=$(realpath -- "${1:?Pass the verified LibreELEC SYSTEM file}")
    docker run --rm --network none -v "$project:/work" -v "$system:/native-system:ro" \
        -e "MEDIA_UID=$(id -u)" -e "MEDIA_GID=$(id -g)" \
        rk3288-debian-builder:trixie /work/media/native-kodi/build-rootfs.sh --container
    exit
fi
system=/native-system
expected=$(python3 -c 'import json; import sys; print(json.load(open(sys.argv[1]))["system_sha256"])' "$here/source.json")
printf '%s  %s\n' "$expected" "$system" | sha256sum -c
test -f "$base"
test ! -e "$output"
work=$(mktemp -d "$project/build/hevc-kodi/native-stage.XXXXXX")
trap 'rm -r -- "$work"' EXIT
tar -xf "$base" -C "$work"

bundle="$work/opt/rk3288-native-kodi"
install -d -m 0755 "$bundle"
install -D -m 0644 "$system" "$bundle/SYSTEM"
install -m 0755 "$here"/{launch-native.sh,mount-native.sh} "$bundle/"
install -d -m 0700 "$bundle/storage"
install -d -m 0755 "$bundle/storage/screenshots"
install -D -m 0600 "$here/guisettings.xml" "$bundle/storage/.kodi/userdata/guisettings.xml"
install -m 0600 "$here/advancedsettings.xml" "$bundle/storage/.kodi/userdata/advancedsettings.xml"
install -D -m 0644 "$here/source.json" "$bundle/source.json"
install -D -m 0644 "$here/rk3288-native-kodi.service" "$work/etc/systemd/system/rk3288-native-kodi.service"
systemctl --root "$work" disable lightdm.service
systemctl --root "$work" enable rk3288-native-kodi.service
systemctl --root "$work" set-default graphical.target
tar --numeric-owner -C "$work" -cpf "$output.partial" .
mv "$output.partial" "$output"
python3 "$project/scripts/rootfs-manifest.py" "$output" native-kodi 1
chown "$MEDIA_UID:$MEDIA_GID" "$output" "$output.json"
