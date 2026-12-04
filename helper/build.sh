#!/usr/bin/env bash
# build hypr-pointer into $1 (default: ~/.cache/omarchy-cu/bin)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out="${1:-${XDG_CACHE_HOME:-$HOME/.cache}/omarchy-cu/bin}"
mkdir -p -- "$out"
tmp="$(mktemp -d -- "$out/.hypr-pointer-build.XXXXXXXX")"
trap 'rm -rf -- "$tmp"' EXIT
xml="$here/wlr-virtual-pointer-unstable-v1.xml"
wayland-scanner client-header "$xml" "$tmp/wlr-virtual-pointer-unstable-v1-client-protocol.h"
wayland-scanner private-code  "$xml" "$tmp/wlr-virtual-pointer-protocol.c"
flags="$(pkg-config --cflags --libs wayland-client)"
read -r -a wayland_flags <<< "$flags"
cc -O2 -Wall -Wextra -I"$tmp" -o "$tmp/hypr-pointer" \
  "$here/hypr-pointer.c" "$tmp/wlr-virtual-pointer-protocol.c" "${wayland_flags[@]}"
mv -f -- "$tmp/hypr-pointer" "$out/hypr-pointer"
echo "$out/hypr-pointer"
