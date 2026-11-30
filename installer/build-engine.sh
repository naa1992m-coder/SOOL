#!/usr/bin/env bash
# Cross-compiles llama-server.exe (CPU, all x86 variants chosen at runtime) for Windows with MinGW.
# Usage: installer/build-engine.sh <llama.cpp source dir> <build dir>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$1"; BUILD="$2"
cmake -S "$SRC" -B "$BUILD" -DCMAKE_TOOLCHAIN_FILE="$HERE/mingw-toolchain.cmake" -DCMAKE_BUILD_TYPE=Release \
  -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
  -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DGGML_OPENMP=OFF -DBUILD_SHARED_LIBS=ON \
  -DCMAKE_C_FLAGS="-include $HERE/mingw-compat.h"
cmake --build "$BUILD" -j"$(nproc)" --target llama-server
ls -la "$BUILD/bin"
