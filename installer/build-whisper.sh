#!/usr/bin/env bash
# Cross-compiles whisper.cpp's command-line transcriber for Windows (offline Arabic dictation):
#   whisper-cli.exe      AVX2/FMA/F16C
#   whisper-cli-avx.exe  AVX only (older Core i7)
# Usage: installer/build-whisper.sh <whisper.cpp source dir> <output dir>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$1"; OUTDIR="$2"
mkdir -p "$OUTDIR"

build() {  # $1 = build dir, $2 = output name, rest = cmake flags
  local bdir="$1" name="$2"; shift 2
  cmake -S "$SRC" -B "$bdir" -DCMAKE_TOOLCHAIN_FILE="$HERE/mingw-toolchain.cmake" -DCMAKE_BUILD_TYPE=Release \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF -DWHISPER_SDL2=OFF -DWHISPER_CURL=OFF \
    -DBUILD_SHARED_LIBS=OFF -DGGML_BACKEND_DL=OFF -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF \
    -DCMAKE_C_FLAGS="-include $HERE/mingw-compat.h" \
    -DCMAKE_EXE_LINKER_FLAGS="-static -static-libgcc -static-libstdc++" "$@"
  cmake --build "$bdir" -j"$(nproc)" --target whisper-cli
  cp "$bdir/bin/whisper-cli.exe" "$OUTDIR/$name"
}

build "$OUTDIR/../wbuild-avx2" whisper-cli.exe -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON
build "$OUTDIR/../wbuild-avx" whisper-cli-avx.exe -DGGML_AVX=ON -DGGML_AVX2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF -DGGML_BMI2=OFF

for f in "$OUTDIR"/whisper*.exe; do
  echo "$f imports:"; x86_64-w64-mingw32-objdump -p "$f" | awk '/DLL Name/{print "   " $3}'
done
