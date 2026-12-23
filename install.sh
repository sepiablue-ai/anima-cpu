#!/usr/bin/env bash
# anima-cpu installer: puts stable-diffusion.cpp's sd-cli and a minimal set of models in ~/anima.
# Safe to run any number of times: files already in place are not downloaded again, and an
# interrupted download resumes where it stopped. Every file is checked against its SHA256 and is
# not put in place unless it matches.
#
# usage: bash install.sh            (set ANIMA_HOME to install elsewhere; the default is ~/anima)
#        bash install.sh --snapref  also installs the SnapRef v3 adapter (764 MB), for drawing the character of a
#                                   reference picture without a LoRA. Once installed, later runs keep it.
#
# Files found in assets/ next to this script are used instead of being downloaded (same SHA256 check).
set -euo pipefail

VERSION=1.1  # of anima-cpu; the changes are listed in README.md

DEST="${ANIMA_HOME:-$HOME/anima}"
SNAPREF=0
for arg in "$@"; do
  case "$arg" in
    --snapref) SNAPREF=1 ;;
    *) printf 'anima-cpu install: unknown option %s (use --snapref or nothing)\n' "$arg" >&2; exit 1 ;;
  esac
done
[ -f "$DEST/snapref_v3.safetensors" ] && SNAPREF=1
ASSETS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/assets"

SNAPREF_MODEL='snapref_v3.safetensors|763737160|bb386052eb97e8339c26711c05d297fbd5e7e555dedf29ab2f01542b62bbc655|https://huggingface.co/0ppxnhximxr/snapref-v3/resolve/main/snapref_v3.safetensors'

# sd-cli: stable-diffusion.cpp master-1239-786ac39 with SnapRef (fork sepiablue-ai/stable-diffusion.cpp, branch
# anima-snapref, c449be7) and the patches in patches/, built with the CMake options of the upstream
# Linux release plus GGML_LLAMAFILE=ON.
# It goes to bin-lowmem/, so that a bin/ or bin-snapref/ of an earlier anima-cpu stays as it is.
SD_TAG=anima-lowmem-5
SD_URL=https://github.com/sepiablue-ai/stable-diffusion.cpp/releases/download/anima-lowmem-5/sd-anima-lowmem-5-9772900-bin-Linux-Ubuntu-24.04-x86_64.zip
SD_SHA=1896577327848811f856e0e5b41a464c53597b0df6a7d3eb09e61f858e388e77

# saved as | bytes | SHA256 | URL
MODELS='
anima-q4.gguf|1384407168|709fceeec6b4f0eb155330c83fd2539406e86c01e431407276a1f31095484782|https://huggingface.co/vanes430/Anima-Turbo-V1.1-GGUF/resolve/main/anima-turbo-v1.1-Q4_K_M.gguf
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
  || say "note: this CPU has no AVX-512. It works, but slower than with it."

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
  elif [ -f "$ASSETS/$out" ]; then
    say "using assets/$out"
    rm -f "$out.part"
    ln "$ASSETS/$out" "$out.part" 2>/dev/null || cp "$ASSETS/$out" "$out.part" || fail "cannot copy $ASSETS/$out"
  elif [ -z "$url" ]; then
    fail "$out has no download address yet; put it in $ASSETS/"
  else
    say "downloading: $out"
    curl -fL --retry 3 -C - -o "$out.part" "$url" || fail "cannot download $url (run this again to resume)"
  fi
  if [ "$(sha_of "$out.part")" != "$sha" ]; then
    rm -f "$out.part"
    fail "SHA256 mismatch for $out (the damaged file was not installed). If it happens again, the file at the source may have changed"
  fi
  mv "$out.part" "$out"
}

mkdir -p "$DEST/loras" "$DEST/outputs"
cd "$DEST"

# --- stable-diffusion.cpp (extracted into bin-lowmem/) ---
if [ "$(cat bin-lowmem/.sd-tag 2>/dev/null || true)" != "$SD_TAG" ] || [ ! -x bin-lowmem/sd-cli ]; then
  fetch "$SD_URL" sd-lowmem.zip "$SD_SHA"
  rm -rf bin-lowmem.new
  if command -v unzip >/dev/null 2>&1; then
    unzip -q -o sd-lowmem.zip -d bin-lowmem.new
  else
    python3 -m zipfile -e sd-lowmem.zip bin-lowmem.new
  fi
  chmod +x bin-lowmem.new/sd-cli bin-lowmem.new/sd-server bin-lowmem.new/*.so* 2>/dev/null || true
  missing=$(ldd bin-lowmem.new/sd-cli 2>/dev/null | awk '/not found/ {print $1}' | tr '\n' ' ' | sed 's/ $//')
  if [ -n "$missing" ]; then
    rm -rf bin-lowmem.new
    case "$missing" in
      *libgomp*) fail "sd-cli needs $missing, which is missing. Install it (e.g. sudo apt install libgomp1), then run this again" ;;
      *) fail "sd-cli needs libraries that are missing: $missing" ;;
    esac
  fi
  started=$(bin-lowmem.new/sd-cli --version 2>&1) || { rm -rf bin-lowmem.new; fail "sd-cli does not start: $started"; }
  printf '%s\n' "$SD_TAG" > bin-lowmem.new/.sd-tag
  rm -rf bin-lowmem && mv bin-lowmem.new bin-lowmem && rm -f sd-lowmem.zip
  say "sd-cli: $started"
fi

# --- models ---
printf '%s\n' "$MODELS" | while IFS='|' read -r name size sha url; do
  [ -n "$name" ] || continue
  fetch "$url" "$name" "$sha" "$size"
done

# --- SnapRef (only with --snapref, or when it was installed before) ---
if [ "$SNAPREF" = 1 ]; then
  printf '%s\n' "$SNAPREF_MODEL" | while IFS='|' read -r name size sha url; do
    fetch "$url" "$name" "$sha" "$size"
  done
fi

# --- what SnapRef read from the reference pictures (refs/cache, about 220 MB each): keep the 5 used last ---
if [ -d refs/cache ]; then
  find refs/cache -maxdepth 1 -type f -name '*.snapref.tmp*' -mmin +60 -delete || true  # left by an interrupted save
  { ls -tu refs/cache/*.snapref 2>/dev/null || true; } | tail -n +6 | while IFS= read -r old; do
    rm -f -- "$old" && say "removed $old (not used lately; it is made again when needed)"
  done
fi

say "anima-cpu v$VERSION, done: $DEST"
ls -lh "$DEST"/*.gguf "$DEST"/*.safetensors "$DEST"/bin-lowmem/sd-cli >&2
exit 0
