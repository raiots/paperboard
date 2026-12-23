#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
dir="$root/assets/fonts"
name=LXGWWenKaiScreen.ttf
url="https://github.com/lxgw/LxgwWenKai-Screen/releases/download/v1.530/$name"
digest=abd13364163e3cd84372b333f2fdcee9efb848634668f1c0ce5788dcd059ee61

if command -v sha256sum >/dev/null; then
  checksum=(sha256sum)
elif command -v shasum >/dev/null; then
  checksum=(shasum -a 256)
else
  echo "error: sha256sum or shasum is required" >&2
  exit 1
fi

verified() {
  local result
  result="$("${checksum[@]}" < "$1")" && [[ "${result%% *}" == "$digest" ]]
}

if [[ -f "$dir/$name" ]] && verified "$dir/$name"; then
  echo "Verified existing $name"
  exit 0
fi

mkdir -p "$dir"
tmp="$(mktemp "$dir/.$name.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
curl --fail --location --retry 2 --connect-timeout 15 --max-time 180 --output "$tmp" "$url"
if ! verified "$tmp"; then
  echo "error: SHA-256 mismatch for $name" >&2
  exit 1
fi
chmod 644 "$tmp"
mv -f "$tmp" "$dir/$name"
echo "Installed $name"
