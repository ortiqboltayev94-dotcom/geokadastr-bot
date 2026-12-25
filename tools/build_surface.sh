#!/usr/bin/env bash
# Raster extent in the local coordinates used in build_city.py, arranged west to east.
# Contains modified Copernicus Sentinel data 2025. No credentials required.
set -euo pipefail
cd "$(dirname "$0")/.."
export GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR GDAL_HTTP_MAX_RETRY=2
src="${1:-/vsicurl/https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/42/T/WL/2025/7/S2A_42TWL_20250701_0_L2A/TCI.tif}"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p frontend/surface
gdalwarp -q -t_srs EPSG:4326 -te 69.083756639877535 41.127361566156615 69.5736150401837 41.459170747074708 \
  -ts 4096 3686 -r bilinear -co TILED=YES -multi -wm 320 "$src" "$tmp/crop.tif"
# Resample to a whole number of rows per strip.
gdalwarp -q -t_srs EPSG:4326 -te 69.083756639877535 41.127361566156615 69.5736150401837 41.459170747074708 \
  -ts 4096 3687 -r bilinear -wm 320 "$tmp/crop.tif" "$tmp/base.tif"
for n in {0..11}; do
  gdal_translate -q -of WEBP -co QUALITY=71 -srcwin "$((n % 4 * 1024))" "$((n / 4 * 1229))" 1024 1229 \
    "$tmp/base.tif" "$tmp/ground-$n.webp"
done
gdal_translate -q -of WEBP -co QUALITY=60 -r average -outsize 1024 922 "$tmp/base.tif" "$tmp/ground-wide.webp"
cp "$tmp"/ground-*.webp frontend/surface/
