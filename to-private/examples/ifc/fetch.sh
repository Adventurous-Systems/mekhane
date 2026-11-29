#!/usr/bin/env bash
# Download the two IFC models used by the phase 5 examples and check their SHA-256.
# Sources, licences and attribution are in README.md beside this script.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dest="${1:-$here/models}"
mkdir -p "$dest"

fetch() {
  local name="$1" sha="$2" url="$3"
  local out="$dest/$name"
  if [ -f "$out" ] && echo "$sha  $out" | sha256sum --check --status; then
    echo "ok       $name (already present)"
    return
  fi
  echo "fetching $name"
  curl --fail --location --silent --show-error --output "$out.part" "$url"
  if ! echo "$sha  $out.part" | sha256sum --check --status; then
    rm -f "$out.part"
    echo "error: $name does not match its recorded SHA-256; not kept" >&2
    exit 1
  fi
  mv "$out.part" "$out"
  echo "ok       $name"
}

# Building A, the donor: Esplanades "Maleva 18" apartment block. (c) Esplan, CC BY 4.0.
fetch building-a-esplanades.ifc \
  b97db10a2cb679a6543ccf4e34cfa8e77753f14e67f51b403e6cd9a819e3748f \
  "https://media.githubusercontent.com/media/buildingsmart-community/Community-Sample-Test-Files/31eb1dd0a0406fb9ebf0ebd823b48e1ec95afc08/IFC%202.3.0.1%20(IFC%202x3)/Esplanades/1807_EP_AR_v18.ifc"

# Building B, the receiver: DigitalHub FM-ARC v2. (c) 2020 RWTH Aachen University, E3D. MIT.
fetch building-b-digitalhub.ifc \
  19d7d02d53c2b88e86890ee236297b12bbb0f7748030cd32ff6a22762e9966bb \
  "https://raw.githubusercontent.com/RWTH-E3D/DigitalHub/36565d529b4dadeca625de2b793d7e16700171e9/Version_2/DigitalHub_FM-ARC_v2.ifc"
