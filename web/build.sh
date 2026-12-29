#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p vendor
if [[ ! -f vendor/cv.js ]] || ! echo 'bd0c3e6448043de04f6a64a12cb7b759f78c3ab8f7c35c9f2e0f71c88bb17103  vendor/cv.js' | sha256sum -c --status; then bash setup.sh; fi
PYTHONPATH=../src python tables.py
cc=("${ZIG_PYTHON:-python}" -m ziglang cc -target wasm32-freestanding -O3 -nostdlib -fno-builtin -ffp-contract=off -Wl,--no-entry -Wl,--export-dynamic -Wl,--export-memory -Wl,-z,stack-size=1048576)
"${cc[@]}" reader.c -o vendor/reader.wasm
"${cc[@]}" -msimd128 reader.c -o vendor/reader-simd.wasm
"${cc[@]}" -msimd128 decoder.c -o vendor/decoder.wasm
