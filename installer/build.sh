#!/usr/bin/env bash
# Builds the single-file Windows installer for AIK3 on Linux.
#
# Inputs (env, with defaults):
#   PY_NUPKG   NuGet "python" 3.12 x64 package (.nupkg)
#   WHEELS     folder with win_amd64 / py3 wheels
#   ENGINE     folder with the Windows llama-server.exe build (+ DLLs)
#   MINGW_DLLS optional extra DLLs to ship next to the engine
#   MODEL      the .gguf model to bundle
#   WHISPER    folder with whisper-cli.exe / whisper-cli-avx.exe (offline speech recognition)
#   WHISPER_MODEL  the whisper ggml model to bundle
#   TESSERACT  folder with tesseract.exe, its DLLs and tessdata/ (ara, eng, osd) — offline text recognition
#   OUT        output folder
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
PY_NUPKG="${PY_NUPKG:-/home/user/aik3-build/dl/python.nupkg}"
WHEELS="${WHEELS:-/home/user/aik3-build/wheels}"
ENGINE="${ENGINE:-/home/user/aik3-build/engine-static/bin}"
MINGW_DLLS="${MINGW_DLLS:-}"   # engines are linked statically; extra runtime DLLs only if a build needs them
MODEL="${MODEL:-/home/user/aik3-build/model/Qwen3.5-2B-Q4_K_M.gguf}"
WHISPER="${WHISPER:-/home/user/aik3-build/whisper-bin/bin}"
WHISPER_MODEL="${WHISPER_MODEL:-/home/user/aik3-build/whisper-model/ggml-small-q5_1.bin}"
TESSERACT="${TESSERACT:-/home/user/aik3-build/tesseract}"
OUT="${OUT:-/home/user/aik3-build/out}"
VERSION="$(python3 -c "import sys; sys.path.insert(0,'$ROOT/app'); from aik3.config import VERSION; print(VERSION)")"
STAGE="$OUT/stage"
KEEP_WHEELS="pymupdf python_docx python_pptx openpyxl pillow arabic_reshaper python_bidi lxml typing_extensions xlsxwriter et_xmlfile cryptography cffi pycparser"

echo "== AIK3 $VERSION"
mkdir -p "$OUT"
if [ -e "$STAGE" ]; then
  # only ever remove our own staging folder
  case "$STAGE" in */aik3-build/out/stage) rm -r -- "$STAGE" ;; *) echo "refusing to remove $STAGE"; exit 1 ;; esac
fi
mkdir -p "$STAGE/Python" "$STAGE/runtime/llama" "$STAGE/runtime/whisper" "$STAGE/models" "$STAGE/setup"

echo "== Python runtime"
TMPX="$OUT/nupkg-x"; [ -e "$TMPX" ] && rm -r -- "$TMPX"
mkdir -p "$TMPX" && unzip -q "$PY_NUPKG" 'tools/*' -d "$TMPX"
cp -r "$TMPX/tools/." "$STAGE/Python/"
rm -r -- "$TMPX"
SP="$STAGE/Python/Lib/site-packages"
find "$SP" -mindepth 1 -maxdepth 1 ! -name README.txt -exec rm -r -- {} +
# trim parts of the stdlib the app never uses
for d in test idlelib tkinter turtledemo ensurepip lib2to3 venv; do [ -e "$STAGE/Python/Lib/$d" ] && rm -r -- "$STAGE/Python/Lib/$d"; done
find "$STAGE/Python" -name '__pycache__' -type d -prune -exec rm -r -- {} +

echo "== Python packages"
for w in $KEEP_WHEELS; do
  f=$(ls "$WHEELS" | grep -i "^${w}-" | grep -E 'win_amd64|none-any|py3-none' | head -1)
  [ -n "$f" ] || { echo "missing wheel for $w"; exit 1; }
  unzip -q -o "$WHEELS/$f" -d "$SP"
  echo "   $f"
done
rm -rf -- "$SP/pymupdf4llm"
find "$SP" -name '__pycache__' -type d -prune -exec rm -r -- {} +

echo "== Engine"
cp "$ENGINE"/llama-server*.exe "$STAGE/runtime/llama/"
for d in "$ENGINE"/*.dll $MINGW_DLLS; do [ -e "$d" ] && cp "$d" "$STAGE/runtime/llama/"; done
[ -e "$STAGE/runtime/llama/llama-server.exe" ] && [ -e "$STAGE/runtime/llama/llama-server-avx.exe" ] || { echo "engine executables missing"; exit 1; }

echo "== Speech recognition"
cp "$WHISPER"/whisper-cli.exe "$WHISPER"/whisper-cli-avx.exe "$STAGE/runtime/whisper/"

echo "== Text recognition (Tesseract)"
if [ -e "$TESSERACT/tesseract.exe" ]; then
  mkdir -p "$STAGE/runtime/tesseract/tessdata"
  cp "$TESSERACT"/tesseract.exe "$TESSERACT"/*.dll "$STAGE/runtime/tesseract/"
  for l in ara eng osd; do cp "$TESSERACT/tessdata/$l.traineddata" "$STAGE/runtime/tesseract/tessdata/"; done
  [ -d "$TESSERACT/tessdata/configs" ] && cp -r "$TESSERACT/tessdata/configs" "$STAGE/runtime/tesseract/tessdata/"
  [ -e "$TESSERACT/LICENSE" ] && cp "$TESSERACT/LICENSE" "$STAGE/runtime/tesseract/" || true
else
  [ -n "${REQUIRE_TESSERACT:-}" ] && { echo "tesseract missing in $TESSERACT"; exit 1; }
  echo "   (not bundled: $TESSERACT/tesseract.exe not found — Windows OCR only)"
fi

echo "== Launcher (AIK3.exe)"
printf '1 ICON "%s"\n' "$ROOT/app/web/aik3.ico" > "$OUT/launcher.rc"
x86_64-w64-mingw32-windres "$OUT/launcher.rc" -O coff -o "$OUT/launcher.res"
x86_64-w64-mingw32-gcc -O2 -municode -mwindows -static "$HERE/launcher/launcher.c" "$OUT/launcher.res" -o "$STAGE/AIK3.exe"
rm -f "$OUT/launcher.rc" "$OUT/launcher.res"

echo "== App"
cp -r "$ROOT/app" "$STAGE/app"
find "$STAGE/app" -name '__pycache__' -type d -prune -exec rm -r -- {} +
# logo.png / aik3.ico are committed in app/web (regenerate with installer/make_icon.py app/web)
cp "$ROOT/README.md" "$STAGE/README.md" 2>/dev/null || true
cp "$HERE/THIRD_PARTY.txt" "$STAGE/THIRD_PARTY.txt"

echo "== Model"
MODEL_FILE="$(basename "$MODEL")"
ln "$MODEL" "$STAGE/models/$MODEL_FILE" 2>/dev/null || cp "$MODEL" "$STAGE/models/$MODEL_FILE"
# WHISPER_MODEL=none builds the lighter "Lite" installer without the speech model
# (voice dictation then stays off until a ggml-*.bin is copied into models/).
if [ "$WHISPER_MODEL" = none ]; then
  WHISPER_FILE=""; SUFFIX="-Lite"
else
  WHISPER_FILE="$(basename "$WHISPER_MODEL")"; SUFFIX=""
  ln "$WHISPER_MODEL" "$STAGE/models/$WHISPER_FILE" 2>/dev/null || cp "$WHISPER_MODEL" "$STAGE/models/$WHISPER_FILE"
fi

echo "== Setup scripts (UTF-8 with BOM for Windows PowerShell 5.1)"
for s in Install-Core.ps1 Configure-Installation.ps1; do
  printf '\xEF\xBB\xBF' > "$STAGE/setup/$s"
  sed 's/^\xEF\xBB\xBF//' "$HERE/$s" | sed 's/$/\r/' >> "$STAGE/setup/$s"
done

# NSIS /x excludes by name at any depth: make sure no other folder is called models/setup
if find "$STAGE" -mindepth 2 \( -name models -o -name setup \) | grep -q .; then
  echo "unexpected nested models/setup entries:"; find "$STAGE" -mindepth 2 \( -name models -o -name setup \); exit 1
fi

echo "== Manifest"
python3 - "$STAGE" "$VERSION" <<'PY'
import hashlib, json, os, sys
stage, version = sys.argv[1], sys.argv[2]
files = []
for root, dirs, names in os.walk(stage):
    rel_root = os.path.relpath(root, stage)
    if rel_root.split(os.sep)[0] == "setup":
        continue
    for n in names:
        p = os.path.join(root, n)
        rel = os.path.relpath(p, stage).replace(os.sep, "/")
        if rel == "manifest.json":
            continue
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        files.append({"path": rel, "size": os.path.getsize(p), "sha256": h.hexdigest()})
files.sort(key=lambda x: x["path"])
with open(os.path.join(stage, "manifest.json"), "w", encoding="utf-8") as f:
    json.dump({"product": "AIK3", "version": version, "files": files}, f, ensure_ascii=False, indent=0)
print("   files:", len(files), " bytes:", sum(x["size"] for x in files))
PY
MANIFEST_SHA=$(sha256sum "$STAGE/manifest.json" | cut -d' ' -f1)

echo "== makensis"
OUTFILE="$OUT/AIK3-Setup$SUFFIX-$VERSION.exe"
makensis -V2 -INPUTCHARSET UTF8 \
  -DSTAGE="$STAGE" -DOUTFILE="$OUTFILE" -DVERSION="$VERSION" \
  -DMANIFEST_SHA="$MANIFEST_SHA" -DMODEL_FILE="$MODEL_FILE" -DWHISPER_FILE="$WHISPER_FILE" \
  "$HERE/AIK3.nsi"
ls -la "$OUTFILE"
sha256sum "$OUTFILE" | tee "$OUTFILE.sha256"
