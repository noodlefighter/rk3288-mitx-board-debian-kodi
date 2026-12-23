#!/usr/bin/env bash
# Convert a clean, previously built Kodi rootfs into a localized release.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project=$(cd -- "$here/../.." && pwd)
if [[ ${1:-} != --container ]]; then
    if [[ $# != 3 || ( $1 != desktop && $1 != native ) ]]; then
        echo 'Usage: build-rootfs.sh desktop|native INPUT.tar OUTPUT.tar' >&2
        exit 2
    fi
    base=$(realpath -- "$2")
    out=$(realpath -m -- "$3")
    [[ -f "$base.json" && "$out" == "$project/"*.tar && ! -e "$out" && ! -e "$out.json" ]]
    mkdir -p -- "$(dirname -- "$out")" "$project/build/kodi-zh" "$project/cache/kodi-addons"
    if ! docker image inspect rk3288-debian-builder:trixie >/dev/null 2>&1; then
        docker build --network host --build-arg APT_PROXY -t rk3288-debian-builder:trixie "$project"
    fi
    exec docker run --rm --network host -v "$project:/work" -v "$base:/input.tar:ro" \
        -v "$base.json:/input.tar.json:ro" -e APT_PROXY -e "MEDIA_UID=$(id -u)" \
        -e "MEDIA_GID=$(id -g)" rk3288-debian-builder:trixie \
        /work/media/zh-cn/build-rootfs.sh --container "$1" "/work/${out#"$project/"}"
fi

profile=$2
out=$3
test ! -e "$out"
if [[ $profile == native ]] && ! command -v unsquashfs >/dev/null; then
    echo 'Rebuild rk3288-debian-builder:trixie from Dockerfile (squashfs-tools required)' >&2
    exit 1
fi
lab=$(python3 - "$profile" <<'PY'
import hashlib, json, sys
profile = sys.argv[1]
metadata = json.load(open("/input.tar.json"))
with open("/input.tar", "rb") as stream:
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
if metadata["sha256"] != digest or metadata["architecture"] != "armhf":
    raise SystemExit("Input rootfs does not match its armhf manifest")
allowed = {"native": {"native-kodi"}, "desktop": {"media", "media-main10"}}
if metadata["profile"] not in allowed[profile]:
    raise SystemExit("Input rootfs does not match requested Kodi profile")
print(int(metadata["lab_serial_root_autologin"]))
PY
)
stage=$(mktemp -d "$project/build/kodi-zh/stage.XXXXXX")
trap 'rm -rf -- "$stage"; rm -f -- "$out.partial"' EXIT
tar -xf /input.tar -C "$stage"
test -f "$stage/usr/share/kodi/system/addon-manifest.xml"
install -D -m 0644 "$project/rootfs-overlay/etc/systemd/network/20-wired.network" \
    "$stage/etc/systemd/network/20-wired.network"
cp --remove-destination /etc/resolv.conf "$stage/etc/resolv.conf"
apt_opts=(-o Acquire::Languages=none -o Acquire::Retries=2 -o Acquire::http::Timeout=45)
if [[ -n ${APT_PROXY:-} ]]; then
    install -d "$stage/run/kodi-zh"
    sed 's|https://|http://|g' "$stage/etc/apt/sources.list" >"$stage/run/kodi-zh/sources.list"
    apt_opts+=(-o Dir::Etc::sourcelist=/run/kodi-zh/sources.list -o Dir::Etc::sourceparts=-
        -o "Acquire::http::Proxy=$APT_PROXY")
fi
# APT verifies cached packages against the signed repository metadata.
if [[ -d "$project/cache/kodi-debs" ]]; then
    find "$project/cache/kodi-debs" -maxdepth 1 -name '*.deb' -exec cp -t "$stage/var/cache/apt/archives" -- {} +
fi
if [[ -d "$project/cache/kodi-apt-lists" ]]; then
    cp -t "$stage/var/lib/apt/lists" -- "$project"/cache/kodi-apt-lists/*
fi
mapfile -t packages <"$here/packages.txt"
chroot "$stage" apt-get "${apt_opts[@]}" update --error-on=any
chroot "$stage" env DEBIAN_FRONTEND=noninteractive apt-get "${apt_opts[@]}" -y --no-install-recommends install "${packages[@]}"
chroot "$stage" apt-get clean
ln -sfn /run/systemd/resolve/stub-resolv.conf "$stage/etc/resolv.conf"

if ! grep -qx 'zh_CN.UTF-8 UTF-8' "$stage/etc/locale.gen"; then
    printf '\n%s\n' 'zh_CN.UTF-8 UTF-8' >>"$stage/etc/locale.gen"
fi
chroot "$stage" locale-gen
printf '%s\n' 'LANG=zh_CN.UTF-8' >"$stage/etc/locale.conf"
ln -sfn ../locale.conf "$stage/etc/default/locale"
install -D -m 0644 "$here/fcitx5-profile" "$stage/home/desktop/.config/fcitx5/profile"
chroot "$stage" chown -R desktop:desktop /home/desktop/.config/fcitx5
python3 "$here/install-kodi.py" "$stage" desktop "$project/cache/kodi-addons"
chroot "$stage" chown -R desktop:desktop /home/desktop/.kodi

if [[ $profile == native ]]; then
    bundle=$stage/opt/rk3288-native-kodi
    native_sources=$project/media/native-kodi
    install -m 0755 "$native_sources/mount-native.sh" "$bundle/"
    advanced=$bundle/storage/.kodi/userdata/advancedsettings.xml
    if [[ ! -e "$advanced" ]]; then
        install -D -m 0600 "$native_sources/advancedsettings.xml" "$advanced"
    fi
    python3 "$here/install-kodi.py" "$stage" native "$project/cache/kodi-addons"
fi

metadata=$stage/usr/share/rk3288-build
install -m 0644 "$here/addons.lock.json" "$metadata/kodi-addons.lock.json"
# shellcheck disable=SC2016
chroot "$stage" dpkg-query -W '-f=${Package}\t${Version}\t${Architecture}\n' >"$metadata/packages.tsv"
tar --numeric-owner --exclude='./run/*' --exclude='./tmp/*' --exclude='./var/lib/apt/lists/*' \
    --exclude='./var/log/*' -C "$stage" -cpf "$out.partial" .
mv -- "$out.partial" "$out"
python3 "$project/scripts/rootfs-manifest.py" "$out" "kodi-$profile-zh-cn" "$lab"
chown "$MEDIA_UID:$MEDIA_GID" "$out" "$out.json"
