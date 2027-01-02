#!/usr/bin/env bash
# Build a separate native test engine; never replace an installed sd-cli/sd-server.
set -euo pipefail
here=$(cd "$(dirname "$0")"; pwd)
repo=$(cd "$here/../.."; pwd)
if [ "$#" != 1 ]; then echo "usage: $0 NEW_WORK_DIR" >&2; exit 2; fi
if [ -e "$1" ]; then echo "choose a new work directory" >&2; exit 2; fi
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
git -C engine apply --check "$repo/patches/x86-snapref-ref-lora-mmap.patch"
git -C engine apply "$repo/patches/x86-snapref-ref-lora-mmap.patch"
cp "$here/generation_test.cpp" "$here/reuse_test.cpp" "$here/page_policy_test.cpp" engine/
cat >>engine/CMakeLists.txt <<'CMAKE'

add_executable(reflo-test generation_test.cpp)
target_link_libraries(reflo-test PRIVATE stable-diffusion)
add_executable(reflo-reuse-test reuse_test.cpp)
target_link_libraries(reflo-reuse-test PRIVATE stable-diffusion)
target_include_directories(reflo-reuse-test PRIVATE src src/core thirdparty include ggml/include)
target_compile_definitions(reflo-reuse-test PRIVATE GGML_MAX_NAME=160)
add_executable(reflo-policy-test page_policy_test.cpp)
target_include_directories(reflo-policy-test PRIVATE src/model/diffusion)
CMAKE
cmake -S engine -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DGGML_BACKEND_DL=OFF -DGGML_CPU_ALL_VARIANTS=OFF -DGGML_LLAMAFILE=ON -DSD_BUILD_SHARED_LIBS=OFF -DSD_BUILD_SHARED_GGML_LIB=OFF -DSD_OPENSSL=OFF -DSD_WEBP=OFF -DSD_WEBM=OFF -DSD_BUILD_PCH=OFF -DSD_SERVER_BUILD_FRONTEND=OFF
cmake --build build --target reflo-test reflo-reuse-test reflo-policy-test -j "${JOBS:-3}"
