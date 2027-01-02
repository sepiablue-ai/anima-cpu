# CPU SnapRef reference LoRA: optional disk backing and adaptive eviction

This is an experimental, **opt-in** patch for Linux CPU on anima-cpu v1.5.1
(`c03f5a8c0b43e0dd14d380ab8e14f4046257c34a`). It is not a replacement for
the direct canonical cache capture already released in v1.5.1. It addresses
the *reference adapter's quantized weights*, not its per-image K/V cache or
the target adapter. The patch can be applied to `anima-lowmem-9` at
`38c71b9c8664349479c1d4187e51ae44b9a0d07d` with the four official GGML patches.
No shipped binary, installer, default, model, WebUI, or other engine patch changes.

## How it works

With `SD_SNAPREF_REF_LORA_MMAP=4` and an existing disk-backed SnapRef cache
directory, a Linux CPU single-reference pass using Q8_0 reference LoRA
with successful direct canonical cache preallocation can allocate its quantized reference tensors in an unnamed, preallocated mmap
file. Tensor placement uses the CPU buffer's alignment; the file is capped at
512 MiB and tmpfs/ramfs are rejected. The canonical cache is reserved before the optional scratch allocation.
If an existing scratch mapping prevents a new canonical reservation, it is
released and reservation retried once. If the canonical reservation fails,
reference capture follows the original heap/in-memory K/V route. If only
scratch allocation fails, the canonical direct capture still runs with heap
reference weights. If direct capture fails after recording, the
optional new mapping is released before reloading heap LoRA and retrying the
original in-memory K/V path. With direct capture disabled the new mode does
not run. The bytes are unchanged. After the inference graph ends, clean file-backed pages may be discarded from the
process mapping and faulted in on later reuse. The file has no directory entry
and is removed by the OS when the mapping is released or the process exits.

One mapping per runner is reused when adapter path, file identity (device,
inode, size, mtime and ctime), scratch directory identity, LoRA type and mode
row match. No persistent shared cache is created. The adapter is assumed
stable while loaded, as in the existing runner. Restart after replacing an
adapter in place. The existing heap path is used when the scratch route is
unavailable; an adapter or scratch identity change during load aborts rather
than caching ambiguous bytes. Disk allocation/write failure handling covers
ordinary reported errors, not OS I/O faults such as SIGBUS.

Auto mode retains clean pages above 2048 MiB of estimated available memory;
otherwise it releases them. The estimate is Linux MemAvailable capped by
visible cgroup v2 memory.max/high minus memory.current at every visible
ancestor. Unknown measurements default to releasing pages, except a
standalone VM reporting a root-only hierarchy with no visible cgroup
filesystem uses host MemAvailable. Hidden parent limits are not knowable.
The check is repeated before subsequent compute if pages were retained.
This is not an OOM guarantee, not a limit on RSS, and the threshold is an
experimental heuristic. MADV_DONTNEED only discards the process's page-table
residency; it does not guarantee immediately freeing kernel page cache.

- Unset or 0: original heap path (default).
- 4: automatic retain/release and reuse (proposed optional mode).
- 1, 2, 3: experimental diagnostic modes for isolated comparison (disk per
  capture, immediate release with reuse, retain clean pages with reuse).
- `SD_SNAPREF_REF_LORA_AUTO_MIN_MB`: experimental threshold override for
  route tests; invalid values choose release. Do not use artificial
  thresholds to claim real low-memory performance.

The first eligible capture writes about 172 MB extra with the tested adapter;
subsequent captures using the same adapter reuse the scratch mapping. This
trades storage I/O for lower anonymous memory. It is not recommended by
default on all hosts. No work is moved onto a GPU, and a successful reference
cache on disk is preserved exactly as before.

## Reported real-VM evaluation (prior experimental build)

A low-available-memory Muse VM, AMD EPYC 9D25 / 4 vCPU, MemTotal 8189768 kB,
existing swap 1048572 kB. No artificial RAM or swap limits were changed.
512x512, 2 Euler/discrete steps, seed 1234, 3 threads, normal generation
without face-fix, identical models and references within each pair. A/B/A
means two fresh reference passes followed by reuse of the first reference.
The run used v1.5.1 with official direct capture, a separate experimental
mapping-prune change enabled equally in both arms, and heap vs automatic
reference-LoRA disk backing as the only varied factor. This PR excludes
the mapping-prune change; the isolated tests below determine independence.

| CFG | pair (order) | sampled peak RSS (MiB) heap → auto | peak anonymous (MiB) heap → auto | wall (s) heap → auto |
|---|---|---:|---:|---:|
| 1 | 1 (heap→auto) | 1829.27 → 1816.46 | 388.08 → 249.35 | 172.48 → 161.01 |
| 1 | 2 (auto→heap) | 2061.54 → 1708.19 | 390.13 → 249.28 | 158.58 → 164.33 |
| 1 | 3 (heap→auto) | 2015.68 → 1860.46 | 386.99 → 251.26 | 157.91 → 154.45 |
| 1 | mean | 1968.83 → 1795.04 (-8.83%) | 388.40 → 249.96 (-35.64%) | 162.99 → 159.93 (-1.88%) |
| 3 | 1 (heap→auto) | 1936.53 → 1942.02 (+0.28%) | 381.47 → 248.97 (-34.73%) | 228.95 → 231.50 (+1.11%) |

All 4 pairs reportedly completed, exact raw RGB and canonical cache hashes
within pairs, no fallback or process swap. CFG1 auto released at observed
cgroup headroom 1746–1925 MiB; CFG3 retained initially and subsequently released
at 2002 MiB. First capture wrote approximately 236.1 MB (heap) vs 408.0 MB
(auto); next reference ~236.1–236.2 MB in both, revisit ~0.8 MB both. The
extra I/O is real. Shared VM variation and only one CFG3 pair make speed
differences inconclusive. System swap was already in use and varied.
These figures are VM-reported results; they are not an assertion of physical
RAM saved or reduced swap. Different CPUs/paths may not match across runs.

## Independent reproduction

Use a Linux x86-64 build host with enough RAM/disk for native compilation,
CMake, Ninja, C/C++ compiler, Git, and Python 3.11+.
Do not build on a constrained VM unless sufficient memory is available.

```sh
bash tools/reflo/build.sh /path/to/new-reflo-build
# Binary locations are under the new build tree; use paths printed by CMake.
# Supply a new empty directory on a disk-backed filesystem for each unit.
build=/path/to/new-reflo-build/build
models=/path/to/anima/models
policy=$(mktemp -d)
"$build/bin/reflo-policy-test" "$policy"
scratch=$(mktemp -d /path/to/disk/reflo-drop-XXXXXX)
"$build/bin/reflo-reuse-test" "$models/snapref_v3.safetensors" "$scratch"
scratch=$(mktemp -d /path/to/disk/reflo-retain-XXXXXX)
TEST_RETAIN=1 "$build/bin/reflo-reuse-test" "$models/snapref_v3.safetensors" "$scratch"
```

The reuse test requires Linux O_TMPFILE and a writable disk-backed directory.
It creates a private copy of the reference adapter to check file identity
invalidation, and never edits the supplied adapter. It may rename its own
empty scratch directory; choose only a fresh directory. It compares 449
tensors (171,581,440 bytes for the supplied adapter) directly, tests reuse
without writes, directory/mode/adapter identity changes and tmpfs heap fallback.

The generation test uses deterministic synthetic RGB references generated by
`setup_run.py`; these differ from the earlier reported Muse fixture.
It tests actual generation and cache equality without distributing weights,
reference images, or a binary.

```sh
python3 tools/reflo/setup_run.py "$build/bin/reflo-test" /path/to/new-reflo-run
cd /path/to/new-reflo-run
python3 benchmark.py preflight "$models"
python3 benchmark.py run pilot --mode 0 --pilot
python3 benchmark.py run heap1 --mode 0
python3 benchmark.py run auto1 --mode 4
python3 benchmark.py compare heap1 auto1
python3 benchmark.py run auto2 --mode 4
python3 benchmark.py run heap2 --mode 0
python3 benchmark.py compare heap2 auto2
# Repeat another pair in opposite order; optionally repeat with --cfg 3 on both.
```

The runner samples /proc status, logs and I/O, verifies model and reference
hashes and compares raw RGB and canonical cache files within each pair. It
avoids artificially modifying the VM and stops a child on critically low
host memory, a visible cgroup OOM-kill increment or timeout. This is a test
safety guard, not production behavior. It is possible for a kernel OOM kill
to occur before the test can stop a process. The test's result directories
are intentionally retained for inspection.

## Scope of isolated validation

The initial isolated patch on v1.5.1 was built independently of the previous cache
mapping, release-on-plain and guarded fallback experiments. No claim is made
for multi-reference, GPU/Mac modes, other LoRA formats, --fast/face-fix, AVX2
only hardware, or high-resolution combinations. The new mode is a candidate
for low-memory use; defaults stay unchanged.

The initial isolated version was applied to exact engine files checked against the
official pinned commit. The policy test passed all 28 checks. The native
reuse test passed on both retain and drop paths, including byte-identical
449 tensors, zero new writes on reuse, all identity changes, tmpfs fallback,
and no named scratch files.

An additional real-generation smoke comparison used the isolated patch with
the same native translation-unit build, Intel Xeon 8370C Linux, 3 threads,
512×512, CFG1, 2 steps, fixed public synthetic RGB fixtures. Each arm
completed A/B/A (6 images total); all 3 paired RGB payloads and both canonical
cache hashes matched. Disk/reuse routes and CFG verified. Sampled peak
anonymous RSS 390.33→247.29 MiB (−36.65%); overall sampled RSS 2563.37→2571.94
MiB (+0.33%). Host memory was roomy, and the auto mode retained pages. The
generation was concurrent with an unrelated clean build; these are strictly
correctness checks, **not speed or host-memory-pressure measurements**.

## Review-driven revision

The canonical direct-capture implementation has its existing 256 MiB
capacity guard (input geometry matters); larger reference caches can bypass
the new route. Availability failure can therefore mean unsupported size or
filesystem, not just low disk space. The optional scratch itself can still
consume ~172 MB between captures, competing with unrelated writers on the
same volume. The canonical file reservation is placed before optional reference-LoRA
disk allocation to avoid consuming space already needed by the canonical
cache. Failed direct capture releases the optional mapping, reloads the
heap reference weights and retries through the upstream route, preserving
the existing heap K/V session. An exceptional scope guard is only attached
to the new resource-owning route; it tears down the graph before releasing
the optional buffer. No unrelated historical-cache guard, pruning or
release-on-plain patch is included. The independent memory measurements
above predate this hardening and are labeled accordingly. In normal direct
capture the quantized reference weight bytes and automatic policy are unchanged.
The initial test showed increased completion RSS on roomy hosts (roughly
162–253 MiB higher in that single run), consistent with retaining clean
file-backed pages; do not interpret anonymous-memory reduction as an equal
reduction in total physical RAM. The test uses `SD_FA_BF16=0` in both arms
to pin attention behavior. The auto policy currently logs every recheck
at INFO, which may be noisy for long generations. Default attention
implementation with BF16 enabled has not been validated in this comparison.
Unexpected C++ exceptions were reviewed at source level but not injected.
A preexisting upstream historical-mapping + failed-save issue remains an
independent fix; this proposal does not promise that all disk-full cases survive.

Fault injection (separate test executable only, not production; no real
disk fill or OS settings changes):

```sh
cc -shared -fPIC -O2 tools/reflo/fault_test.c -ldl -o /tmp/reflo-fault.so
python3 tools/reflo/fault_check.py "$build/bin/reflo-test" "$models" \
  /tmp/reflo-fault.so /path/to/new-fault-run
```

For the route-specific test in a roomy host, run `benchmark.py run
auto-switch --mode 4 --adaptive-switch` and compare against heap. The
driver sets an artificially high **decision threshold**, not an OS memory
limit, for the first and revisit generation and reverts it during the
second fresh reference. The forced-drop threshold is the supported maximum 1048576 MiB (1 TiB);
the retain branch still requires actual effective headroom above 2048 MiB
(including visible cgroup limits). This proves both policy branches, not a
performance comparison. Each pair checks exact pixels/caches.

### Final revision local validation (Linux)

- Clean source clone of the pinned engine and GGML: all official patches
  applied; native build of all three test binaries completed. Recompiled
  changed engine translation unit and both test binaries after review;
  final test driver rebuilt against that clean-build static archive. No
  installed binary was replaced.
- 28/28 policy tests passed; both adapter reuse tests again passed
  byte-for-byte for all 449 tensors including invalidation, no new writes
  on reuse, and heap fallback. Empty-cache owns(nullptr) regression passed.
- 512×512 CFG1 A/B/A: heap vs mode4 threshold-switch, 6/6 images completed,
  3/3 paired raw RGB and 2/2 canonical cache hashes exact; route, CFG,
  and decode paths verified. Peak sampled anonymous memory
  383.56→247.45 MiB; peak sampled RSS 2550.60→2575.54 MiB.
  Scratch resident pages after A/B/revisit: 0 / 158.07 / 0 MiB.
  First write_bytes 235696128→407277568; B 235692032 both;
  revisit 806912 both. This artificial threshold route test is **not**
  a real low-memory or speed benchmark.
- Final 256×256 expanded fault suite: 23 images generated across heap
  baseline, five three-image fault/direct-off cases, first-only failed
  save in each mode, and one threshold-switch sequence. Every comparison
  passed. Raw RGB/canonical cache matched where a cache was expected;
  the single-reference forced failed-save case correctly produced the
  same picture and no canonical file. Both canonical and scratch ENOSPC,
  direct commit failure, retained-scratch blocking canonical reserve
  (release and retry), direct-disabled heap path, failed canonical save,
  and both automatic branches passed. No scratch mapping remained after
  direct-commit fallback or failed save. Adaptive switch with max allowed
  valid threshold logged actual drop→retain→drop and corresponding
  process-mapped residency.
- Independent Claude and Gemini reviews identified storage ordering,
  fallback session lifetime and test coverage issues; addressed the
  substantive findings and obtained follow-up reviews with no remaining
  substantive C++ correctness/safety blocker conditional on tests.
  Both conditions were verified by the local tests above.

The revised standalone patch has not yet been measured in the real
low-memory Muse VM; the earlier prototype's measurements are explicitly
separated above. No claim of an official performance gain, no default
change, and no prebuilt distribution in this PR.
