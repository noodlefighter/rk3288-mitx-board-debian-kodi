#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
backend=native
profile=minimal
output="$root/build/rootfs.tar"
admin_key=
serial_autologin=0
while (($#)); do
    case "$1" in
        --docker) backend=docker; shift;;
        --profile) profile=${2:?}; shift 2;;
        --output) output=${2:?}; shift 2;;
        --admin-key) admin_key=${2:?}; shift 2;;
        --lab-serial-autologin) serial_autologin=1; shift;;
        -h|--help) echo "Usage: $0 [--docker] [--profile minimal|desktop|audio] [--output rootfs.tar] [--admin-key PUBLIC_KEY] [--lab-serial-autologin]"; exit 0;;
        *) echo "Unknown argument: $1" >&2; exit 2;;
    esac
done
[[ $profile == minimal || $profile == desktop || $profile == audio ]] || exit 2
output=$(realpath -m -- "$output")
[[ "$output" == "$root/"* && "$output" == *.tar ]] || { echo 'Output must be a .tar inside debian/' >&2; exit 1; }
[[ ! -e "$output" ]] || { echo "Refusing to overwrite $output" >&2; exit 1; }
[[ -n "$admin_key" || $serial_autologin == 1 ]] || { echo 'Provide --admin-key or explicitly enable --lab-serial-autologin for the lab' >&2; exit 1; }
if [[ -n "$admin_key" ]]; then
    [[ -f "$admin_key" ]] || exit 1
    mkdir -p "$root/build/inputs"
    if [[ $(realpath -- "$admin_key") != "$root/build/inputs/admin.pub" ]]; then
        install -m 0644 "$admin_key" "$root/build/inputs/admin.pub"
    fi
    admin_key="$root/build/inputs/admin.pub"
fi
if [[ $backend == docker ]]; then
    # Keep mmdebstrap's large temporary root on the workspace filesystem.
    mkdir -p "$root/build/mmdebstrap-tmp"
    # A per-run APT proxy URL must not rebuild the large builder layer.
    # Rebuild deliberately with REBUILD_BUILDER=1 after Dockerfile changes.
    if [[ ${REBUILD_BUILDER:-0} == 1 ]] || ! docker image inspect rk3288-debian-builder:trixie >/dev/null 2>&1; then
        docker build --network=host --build-arg APT_PROXY -t rk3288-debian-builder:trixie "$root"
    fi
    args=(--profile "$profile" --output "/work/${output#"$root/"}")
    [[ -z "$admin_key" ]] || args+=(--admin-key /work/build/inputs/admin.pub)
    [[ $serial_autologin == 0 ]] || args+=(--lab-serial-autologin)
    docker run --rm --network host -v "$root:/work" \
        -e "BUILD_OWNER_UID=$(id -u)" -e "BUILD_OWNER_GID=$(id -g)" \
        -e MMDEBSTRAP_CONTAINER=1 -e APT_PROXY -e TMPDIR=/work/build/mmdebstrap-tmp \
        rk3288-debian-builder:trixie /work/scripts/build-rootfs.sh "${args[@]}"
    exit
fi
command -v mmdebstrap >/dev/null || { echo 'Install mmdebstrap, or use --docker' >&2; exit 1; }
mkdir -p -- "$(dirname -- "$output")"
export BOARD_ADMIN_KEY="$admin_key" BOARD_SERIAL_AUTOLOGIN="$serial_autologin" BOARD_PROFILE="$profile"
packages=$(sed '/^[[:space:]]*#/d;/^[[:space:]]*$/d' "$root/config/packages-minimal.txt")
if [[ $profile == desktop ]]; then
    packages+=$'\n'$(sed '/^[[:space:]]*#/d;/^[[:space:]]*$/d' "$root/config/packages-desktop.txt")
fi
if [[ $profile == audio ]]; then
    packages+=$'\n'$(sed '/^[[:space:]]*#/d;/^[[:space:]]*$/d' "$root/config/packages-audio.txt")
fi
packages=$(printf '%s\n' "$packages" | paste -sd, -)
mode=unshare
extra=()
if [[ $(id -u) == 0 ]]; then mode=root; fi
if [[ ${MMDEBSTRAP_CONTAINER:-0} == 1 ]]; then
    # Docker already isolates the build. Avoid privileged /proc and /sys mounts;
    # this does not skip APT signatures, package verification or configuration.
    extra+=(--skip=chroot/mount)
fi
protocol=https
if [[ -n ${APT_PROXY:-} ]]; then
    extra+=(--aptopt="Acquire::http::Proxy \"$APT_PROXY\"" --aptopt='Acquire::http::Timeout "120"')
    protocol=http
fi
mmdebstrap --mode="$mode" --format=tar --variant=minbase --architectures=armhf \
    --components=main --include="$packages" \
    --customize-hook="$root/scripts/customize-rootfs.sh" "${extra[@]}" \
    trixie "$output.partial" \
    "deb $protocol://deb.debian.org/debian trixie main" \
    "deb $protocol://deb.debian.org/debian trixie-updates main" \
    "deb $protocol://security.debian.org/debian-security trixie-security main"
mv -- "$output.partial" "$output"
python3 "$root/scripts/rootfs-manifest.py" "$output" "$profile" "$serial_autologin"
if [[ -n ${BUILD_OWNER_UID:-} && -n ${BUILD_OWNER_GID:-} ]]; then
    chown "$BUILD_OWNER_UID:$BUILD_OWNER_GID" "$output" "$output.json"
fi
