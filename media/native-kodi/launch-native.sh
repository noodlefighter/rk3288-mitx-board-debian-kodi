#!/bin/bash
set -euo pipefail
bundle=$(cd -- "$(dirname -- "$0")" && pwd)
# Keep the Linux device and network interfaces, but keep all mounts private.
exec unshare --mount --propagation private "$bundle/mount-native.sh"
