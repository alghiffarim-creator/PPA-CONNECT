#!/usr/bin/env bash
# Run from the repository root. Requires Android SDK build-tools and ClamAV on PATH.
set -euo pipefail
apk=backend/app/downloads/PPA-Radar-V10.5.1-Android.apk
signer=18085891a733531a26278a825130e18386e022803a36d59ebc1184fd495c0904
sum=$(sha256sum "$apk" | cut -d' ' -f1)
grep -Fq "RADAR_APK_SHA256 = \"$sum\"" backend/app/main.py
grep -Fq "<code>$sum</code>" frontend/src/social.jsx
zipalign -c -P 16 4 "$apk"
cert=$(apksigner verify --verbose --print-certs "$apk")
echo "$cert"
grep -Fxq 'Number of signers: 1' <<<"$cert"
grep -Fxq "Signer #1 certificate SHA-256 digest: $signer" <<<"$cert"
info=$(aapt dump badging "$apk")
grep -F "package: name='id.ppa.radar.production' versionCode='5' versionName='10.5.1'" <<<"$info"
if grep -q 'application-debuggable' <<<"$info"; then exit 1; fi
args=()
if [[ -n "${CLAM_DB:-}" ]]; then args+=("--database=$CLAM_DB"); fi
clamscan "${args[@]}" --fail-if-cvd-older-than=7 --alert-exceeds-max=yes --scan-archive=yes "$apk"
echo "$sum  $apk"
