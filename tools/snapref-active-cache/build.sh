#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")"; pwd)
repo=$(cd "$here/../.."; pwd)
if [ "$#" != 1 ] || [ -e "$1" ]; then echo "usage: $0 NEW_WORK_DIR" >&2; exit 2; fi
work=$(mkdir -p "$1" && cd "$1" && pwd)
cd "$work"
git clone --depth 1 --branch anima-lowmem-9 https://github.com/sepiablue-ai/stable-diffusion.cpp.git engine
git -C engine submodule update --init --depth 1 ggml
test "$(git -C engine rev-parse HEAD)" = 38c71b9c8664349479c1d4187e51ae44b9a0d07d
test "$(git -C engine/ggml rev-parse HEAD)" = 5db9ef67837ac4595b7d1470ef8070bf6c69b0f3
for p in ggml_attention ggml_cpu_opt fast_ggml avx_vnni_ggml; do
    git -C engine/ggml apply --check "$repo/patches/$p.patch"
    git -C engine/ggml apply "$repo/patches/$p.patch"
done
cp "$here/persistent_cache_test.cpp" engine/
cat >>engine/CMakeLists.txt <<'CMAKE'

add_executable(snapref-cache-test persistent_cache_test.cpp)
target_link_libraries(snapref-cache-test PRIVATE stable-diffusion)
CMAKE
cmake -S engine -B native-build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DGGML_BACKEND_DL=OFF -DGGML_CPU_ALL_VARIANTS=OFF -DGGML_LLAMAFILE=ON -DSD_BUILD_SHARED_LIBS=OFF -DSD_BUILD_SHARED_GGML_LIB=OFF -DSD_OPENSSL=OFF -DSD_WEBP=OFF -DSD_WEBM=OFF -DSD_BUILD_PCH=OFF -DSD_SERVER_BUILD_FRONTEND=OFF
cmake --build native-build --target snapref-cache-test -j "${JOBS:-3}"
mkdir -p build/official build/guard-only
cp native-build/bin/snapref-cache-test build/official/test
git -C engine apply --check "$repo/patches/x86-snapref-active-cache-guard.patch"
git -C engine apply "$repo/patches/x86-snapref-active-cache-guard.patch"
cmake --build native-build --target snapref-cache-test -j "${JOBS:-3}"
cp native-build/bin/snapref-cache-test build/guard-only/test
cc -shared -fPIC -O2 "$here/reopen_fault.c" -ldl -o build/reopen_fault.so
cp "$here/check_guard.py" "$here/models.json" "$work"
