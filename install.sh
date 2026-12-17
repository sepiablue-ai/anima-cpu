#!/usr/bin/env bash
# anima-cpu installer: puts stable-diffusion.cpp's sd-cli and a minimal set of models in ~/anima.
# Safe to run any number of times: files already in place are not downloaded again, and an
# interrupted download resumes where it stopped. Every file is checked against its SHA256 and is
# not put in place unless it matches.
#
# usage: bash install.sh            (set ANIMA_HOME to install elsewhere; the default is ~/anima)
#        bash install.sh --snapref  also installs SnapRef (drawing the character of a reference picture without a
#                                   LoRA): an sd-cli with SnapRef in bin-snapref/ and the SnapRef v3 adapter (764 MB).
#                                   bin/ stays the upstream sd-cli. Once installed, later runs keep it up to date.
set -euo pipefail

DEST="${ANIMA_HOME:-$HOME/anima}"
SNAPREF=0
for arg in "$@"; do
  case "$arg" in
    --snapref) SNAPREF=1 ;;
    *) printf 'anima-cpu install: unknown option %s (use --snapref or nothing)\n' "$arg" >&2; exit 1 ;;
  esac
done
[ -d "$DEST/bin-snapref" ] && SNAPREF=1

# SnapRef: stable-diffusion.cpp master-1239-786ac39 with SnapRef for Anima ported to it, from the release of the fork
# sepiablue-ai/stable-diffusion.cpp (branch anima-snapref), built by its GitHub Actions with the same CMake options as
# the upstream Linux release. Only with --snapref; it goes to bin-snapref/, next to the upstream sd-cli in bin/.
SNAPREF_TAG=anima-snapref-1
SNAPREF_URL=https://github.com/sepiablue-ai/stable-diffusion.cpp/releases/download/anima-snapref-1/sd-anima-snapref-1-c449be7-bin-Linux-Ubuntu-24.04-x86_64.zip
SNAPREF_SHA=786609de3d946f819825677ee94caede3a3828711f10d705ce198b31a5583112
SNAPREF_MODEL='snapref_v3.safetensors|763737160|bb386052eb97e8339c26711c05d297fbd5e7e555dedf29ab2f01542b62bbc655|https://huggingface.co/0ppxnhximxr/snapref-v3/resolve/main/snapref_v3.safetensors'

# Pin stable-diffusion.cpp to the release we measured (master builds come out daily, and options change)
SD_TAG=master-1239-786ac39
SD_ZIP=sd-master-786ac39-bin-Linux-Ubuntu-24.04-x86_64.zip
SD_SHA=8fecdcc8955c9612c614ac21e2c8b792a8d118b19b0ea1b2eea6aa6810b907f3

# saved as | bytes | SHA256 | URL
MODELS='
anima-q3.gguf|1022137472|69af190a5ac1befeea4afe0d0c87fb38b81c0fa753d22069199cf629e3b4fe03|https://huggingface.co/vanes430/Anima-Turbo-V1.1-GGUF/resolve/main/anima-turbo-v1.1-Q3_K_M.gguf
qwen3-q4.gguf|383270080|7ba759e9ce54b7d059d19a64aa6f6365ac07cc522fdd33c34ccec4487f37b798|https://huggingface.co/mradermacher/Qwen3-0.6B-Base-GGUF/resolve/main/Qwen3-0.6B-Base.Q4_K_S.gguf
vae.safetensors|253806246|a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f|https://huggingface.co/Comfy-Org/Qwen-Image/resolve/main/split_files/vae/qwen_image_vae.safetensors
taew.safetensors|22642902|04766eac0221b5390b985ae3fdcca652cbb4b1e8b82b28ea7ff89dfad1b1a93f|https://raw.githubusercontent.com/madebyollin/taehv/0ad83bb8fdc48e9e94138704e939d500a3b43660/safetensors/taew2_1.safetensors
'

fail() { printf 'anima-cpu install: %s\n' "$1" >&2; exit 1; }
say() { printf '%s\n' "$1" >&2; }

[ "$(uname -s)" = Linux ] || fail "this is for Linux only, not $(uname -s)"
[ "$(uname -m)" = x86_64 ] || fail "this is for x86_64 only, not $(uname -m)"
for c in curl sha256sum; do
  command -v "$c" >/dev/null 2>&1 || fail "$c is needed"
done
command -v unzip >/dev/null 2>&1 || command -v python3 >/dev/null 2>&1 \
  || fail "unzip or python3 is needed to extract the zip"
grep -qw avx512f /proc/cpuinfo \
  || say "note: this CPU has no AVX-512. It works, but slower than the times in the README."

sha_of() { sha256sum "$1" | cut -d' ' -f1; }
size_of() { wc -c < "$1" | tr -d ' '; }

# fetch URL OUT SHA256 [BYTES]
# Uses OUT as is when it exists with the right size. Otherwise downloads into OUT.part
# (resuming a partial one), checks it, and only then moves it into place.
fetch() {
  local url=$1 out=$2 sha=$3 size=${4:-}
  if [ -f "$out" ]; then
    if [ -n "$size" ] && [ "$(size_of "$out")" = "$size" ]; then return 0; fi
    if [ -z "$size" ] && [ "$(sha_of "$out")" = "$sha" ]; then return 0; fi
    say "$out is damaged; downloading it again"
    rm -f "$out"
  fi
  if [ -n "$size" ] && [ -f "$out.part" ] && [ "$(size_of "$out.part")" = "$size" ]; then
    : # downloaded, but stopped before it was moved into place
  else
    say "downloading: $out"
    curl -fL --retry 3 -C - -o "$out.part" "$url" || fail "cannot download $url (run this again to resume)"
  fi
  if [ "$(sha_of "$out.part")" != "$sha" ]; then
    rm -f "$out.part"
    fail "SHA256 mismatch for $out (the damaged download was removed). If it happens again, the file at the source may have changed"
  fi
  mv "$out.part" "$out"
}

mkdir -p "$DEST/loras" "$DEST/outputs"
cd "$DEST"

# --- stable-diffusion.cpp (extracted into bin/) ---
if [ "$(cat bin/.sd-tag 2>/dev/null || true)" != "$SD_TAG" ] || [ ! -x bin/sd-cli ]; then
  fetch "https://github.com/leejet/stable-diffusion.cpp/releases/download/$SD_TAG/$SD_ZIP" sd.zip "$SD_SHA"
  rm -rf bin.new
  if command -v unzip >/dev/null 2>&1; then
    unzip -q -o sd.zip -d bin.new
  else
    python3 -m zipfile -e sd.zip bin.new
  fi
  chmod +x bin.new/sd-cli bin.new/sd-server bin.new/*.so* 2>/dev/null || true
  missing=$(ldd bin.new/sd-cli 2>/dev/null | awk '/not found/ {print $1}' | tr '\n' ' ' | sed 's/ $//')
  if [ -n "$missing" ]; then
    rm -rf bin.new
    case "$missing" in
      *libgomp*) fail "sd-cli needs $missing, which is missing. Install it (e.g. sudo apt install libgomp1), then run this again" ;;
      *) fail "sd-cli needs libraries that are missing: $missing" ;;
    esac
  fi
  started=$(bin.new/sd-cli --version 2>&1) || { rm -rf bin.new; fail "sd-cli does not start: $started"; }
  printf '%s\n' "$SD_TAG" > bin.new/.sd-tag
  rm -rf bin && mv bin.new bin && rm -f sd.zip
  say "sd-cli: $started"
fi

# --- models ---
printf '%s\n' "$MODELS" | while IFS='|' read -r name size sha url; do
  [ -n "$name" ] || continue
  fetch "$url" "$name" "$sha" "$size"
done

# --- SnapRef (only with --snapref, or when it was installed before) ---
if [ "$SNAPREF" = 1 ]; then
  if [ "$(cat bin-snapref/.sd-tag 2>/dev/null || true)" != "$SNAPREF_TAG" ] || [ ! -x bin-snapref/sd-cli ]; then
    fetch "$SNAPREF_URL" sd-snapref.zip "$SNAPREF_SHA"
    rm -rf bin-snapref.new
    if command -v unzip >/dev/null 2>&1; then
      unzip -q -o sd-snapref.zip -d bin-snapref.new
    else
      python3 -m zipfile -e sd-snapref.zip bin-snapref.new
    fi
    chmod +x bin-snapref.new/sd-cli bin-snapref.new/sd-server bin-snapref.new/*.so* 2>/dev/null || true
    started=$(bin-snapref.new/sd-cli --version 2>&1) || { rm -rf bin-snapref.new; fail "sd-cli with SnapRef does not start: $started"; }
    printf '%s\n' "$SNAPREF_TAG" > bin-snapref.new/.sd-tag
    rm -rf bin-snapref && mv bin-snapref.new bin-snapref && rm -f sd-snapref.zip
    say "sd-cli with SnapRef: $started"
  fi
  printf '%s\n' "$SNAPREF_MODEL" | while IFS='|' read -r name size sha url; do
    fetch "$url" "$name" "$sha" "$size"
  done
fi

say "done: $DEST"
ls -lh "$DEST"/*.gguf "$DEST"/*.safetensors "$DEST"/bin/sd-cli >&2
[ "$SNAPREF" = 1 ] && ls -lh "$DEST"/bin-snapref/sd-cli >&2
exit 0
