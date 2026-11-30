#!/usr/bin/env bash
# Cross-compiles llama-server for Windows with MinGW as self-contained static executables:
#   llama-server.exe      AVX2/FMA/F16C  (Intel 4th gen "Haswell" and newer, AMD Zen)
#   llama-server-avx.exe  AVX only       (older Sandy/Ivy Bridge Core i7)
# The app picks the right one at runtime (see app/aik3/config.py).
# Usage: installer/build-engine.sh <llama.cpp source dir> <output dir>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$1"; OUTDIR="$2"
mkdir -p "$OUTDIR"

build() {  # $1 = build dir, $2 = output name, rest = cmake flags
  local bdir="$1" name="$2"; shift 2
  cmake -S "$SRC" -B "$bdir" -DCMAKE_TOOLCHAIN_FILE="$HERE/mingw-toolchain.cmake" -DCMAKE_BUILD_TYPE=Release \
    -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
    -DBUILD_SHARED_LIBS=OFF -DGGML_BACKEND_DL=OFF -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF \
    -DCMAKE_C_FLAGS="-include $HERE/mingw-compat.h" \
    -DCMAKE_EXE_LINKER_FLAGS="-static -static-libgcc -static-libstdc++" "$@"
  cmake --build "$bdir" -j"$(nproc)" --target llama-server
  cp "$bdir/bin/llama-server.exe" "$OUTDIR/$name"
}

build "$OUTDIR/../build-avx2" llama-server.exe -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON
build "$OUTDIR/../build-avx" llama-server-avx.exe -DGGML_AVX=ON -DGGML_AVX2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF -DGGML_BMI2=OFF

for f in "$OUTDIR"/*.exe; do
  echo "$f imports:"; x86_64-w64-mingw32-objdump -p "$f" | awk '/DLL Name/{print "   " $3}'
done
