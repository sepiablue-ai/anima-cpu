# SnapRef active-reference guard (candidate)

The v1.5.1 engine (anima-lowmem-9 at 38c71b9c8664349479c1d4187e51ae44b9a0d07d)
uses the total count of file-backed mappings to decide whether the in-memory
K/V cache can be cleared. Historic reference mappings may meet the count even
when the current reference could not be saved or reopened. Clearing the
in-memory K/V then causes a missing K/V assertion in ATTEND. This fix
precomputes exact active keys, verifies that every active key owns a valid
disk mapping before clearing the cache, and reuses the same keys for attention.
This changes no memory optimization setting or canonical cache data. It
is a standalone correction. Scope: Linux CPU SnapRef with persistent context.

Keep the patch separate from the optional mapping pruning and from the
experimental ref-LoRA disk backing branch. If evaluating alongside upstream
PR #13, apply its patch first and then the guard patch (apply check verified).
Existing distribution and installer unchanged.

The 2026-12-31 prototype had reproduced the failure in v1.4 and validated
mixed 2-reference, reopen failure and repeated references. The independent v1.5.1 results are below. No external PR has been submitted at the time of this preparation.

## v1.5.1 independent verification
Exact engine source verified and original, guard-only and later pruning
Anima translation units built separately with the same official-patched GGML
and checked native static libraries. Linux x86-64 Intel Xeon 8370C, Q4_K_M
Turbo v1.1, 3 threads, 256×256, seed1234, 2 Euler/discrete steps, BF16
attention explicitly off in both arms. Synthetic RGB references only.

| Scenario | Original | Guard-only |
|---|---|---|
| A then new B, canonical cache save blocked | SIGABRT after A | 4/4 complete, blocked B = later B |
| A then B saved successfully, read-only reopen deliberately fails (direct capture disabled) | SIGABRT after A | 4/4 complete, B = later B |
| A, C, then two references AB with cache path blocked, CFG2 | SIGABRT after A,C | 6/6 complete, blocked AB = later AB |
| Ordinary A→B→C→A | 4/4 complete | 4/4 complete, all paired RGB and 3 canonical cache hashes exact |

Both reopen failure logs contain the initial lookup failure, a successful
save to the canonical file, and the injected read-only reopen failure;
the baseline stops at the expected request. No operating system or VM limits
were changed; the test changes only its own generated cache folder, and the
reopen interposer is used only by its test process. In a baseline abort the
test directory can retain temporary test artifacts. No production directory
or real user image is edited. The guard does not promise that every possible
disk or memory failure can recover.

Claude and Gemini reviewed the exact guard implementation separately and
found no substantive C++ defect. Their test conditions (failure stage,
reopen after save, file count and normal path comparison) were verified.
No configuration or model changes; no prebuilt binaries distributed.

## Reproduction
On a Linux build machine with CMake, Ninja, Git, a compiler and Python 3.11+:
```sh
bash tools/snapref-active-cache/build.sh /path/to/new-guard-work
# Link only your existing model directory into this isolated work directory:
ln -s /path/to/model-directory /path/to/new-guard-work/models
cd /path/to/new-guard-work
python3 check_guard.py
```
The helper prepares the pinned native engine without PCH, then builds the
official test binary and the guard-only test binary after applying the patch.
The run checks model SHA-256, intentionally reproduces three baseline aborts
(core dumps disabled), compares the successful fixed runs and normal outputs.
It requires sufficient disk/memory to compile and generate; outputs stay in
the test work directory. The external build helper has been syntax checked;
the above measured proof used the equivalent separately compiled translation
units and verified native archives rather than another full clean build.
Compatibility with PR #13 was verified by apply check in the documented
order; combined runtime is a separate validation.
