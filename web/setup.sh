#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p vendor
curl -fsSL https://registry.npmjs.org/@techstark/opencv-js/-/opencv-js-4.12.0-release.1.tgz |
  tar xzO package/dist/opencv.js > vendor/cv.js.tmp
echo 'bd0c3e6448043de04f6a64a12cb7b759f78c3ab8f7c35c9f2e0f71c88bb17103  vendor/cv.js.tmp' | sha256sum -c -
mv vendor/cv.js.tmp vendor/cv.js
