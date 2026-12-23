# Measurements

Why anima-cpu's settings are what they are. The skill (`skills/anima-cpu/SKILL.md`) keeps only what an agent acts on; the numbers behind it are here.

Unless stated otherwise: Muse's VM (7.8 GB RAM, AMD CPU with AVX-512 / VNNI / BF16 where sd.cpp picks its `zen4` backend, 4 vCPUs that behave like about 1.5 cores), sd-cli `master-1239-786ac39`, the command in SKILL.md (`-t 2`, seed 42), measured on 2026-12-13.

## Time per image on Muse

Muse's CPUs are shared, so the same command runs at different speeds through the day.

| Setting | CPU idle | CPU busy |
|---|---|---|
| 512×512, 4 steps | 1 min 32 s | about 2 min 25 s (144.6 to 149.9 s) |
| 512×768, 8 steps | about 3 min (2 min 42 s with `--cache-mode easycache`) | about 7 min (421 s, with 385 MB free memory) |
| 512×768, 10 steps | 5 min 7 s | not measured |
| 512×512, 4 steps, with a LoRA | not measured | 198.1 s |

Breakdown of one busy run at 512×512, 4 steps (148.2 s): sampling 118.8 s, VAE decode 25.7 s, prompt encoding about 2 s.

### The slowdown is the VM, not the sd.cpp build

| sd-cli | Same conditions, same time |
|---|---|
| `da52b0f` (the build that gave 92 s) | 145.9 s |
| `master-1239-786ac39` (pinned by install.sh) | 144.6 s |

### Free memory

| Free memory before the run | Sampling | VAE decode | Total |
|---|---|---|---|
| 385 MB (`available` in `free -m`) | 128.7 s | 47.2 s | 179.5 s |
| 1767 MB | 118.8 s | 25.7 s | 148.2 s |

With little free memory, the decoder's buffer (1728 MB at 512×512, 2592 MB at 512×768) pushes the VM into swap.

## Options

| Option | Result | Used |
|---|---|---|
| `--taesd taew.safetensors` (TAEHV tiny VAE) | VAE decode 179 s → 27 s; no visible loss | yes |
| `-t 2` instead of 4 threads | 4 threads were slower on Muse's shared cores | yes |
| `--vae-tiling` | peak memory 1831 MB → 1152 MB, decode 25.7 s → 41.0 s at 512×512 (512×768, 8 steps: 469.9 s in total); no visible seams | only when memory is short |
| `--cache-mode easycache` | 512×768, 8 steps: 2 min 59 s → 2 min 42 s; little effect at 4 steps | optional |
| `--conv-direct` (formerly `--diffusion-conv-direct` / `--vae-conv-direct`) | 1 min 39 s vs 1 min 32 s without | no |
| `--linear-type i8` | WSL2: images identical to the bit and the time unchanged, so it does not apply to the Q3_K model | no |
| `--attn-type int8` | does not start on a CPU ("INT8 attention is unavailable on CPU") | no |

## Models

- **Anima Turbo v1.1 Q3_K_M** (about 975 MB) is the standard. The Q4 build (about 1.2 GB) ran out of memory at 832×1216 and took over 12 minutes at 512×768.
- **4 steps** is below Anima Turbo's recommended 8 to 12, but the images did not break down.
- A build merged with the 4-step distillation LoRA sorryhyun/anima-turbo-4step was rejected for quality.
- Q3 quantization and TAEHV soften the lines somewhat.

## Prompts

- With `--cfg-scale 1`, the negative prompt has no effect: on WSL2, the images with and without `-n "old, retro, cel shading"` were identical to the bit. With CFG, the result is `uncond + scale × (cond − uncond)`, which is `cond` alone when the scale is 1.
- `--vae` can be left out when `--taesd` is given: the images were identical to the bit and peak memory was about the same (WSL2). Not yet changed in the skill.

## LoRAs

- A character LoRA (about 132 MB, rank 16) converted to 1428 tensors (DiT 840 + TE 588), all applied, on WSL2 and on Muse.
- A LoRA slows sampling down: WSL2 50 s → 57 s; Muse, one run after the other, 122.6 s → 168.0 s (149.9 s → 198.1 s in total). For a quantized model sd.cpp adds the LoRA in the forward pass at every step (`LoRA apply mode: forward`); merging it into the weights (`--lora-apply-mode merge`) is only chosen for unquantized or INT8 weights.

## WSL2 reference

Intel Core i3-12100F (AVX2 / AVX-VNNI, no AVX-512, sd.cpp's `alderlake` backend), `-t 4`, 512×512, 4 steps: about 50 s (sampling 44 to 49 s, decode 5 s), peak memory 1.92 GB.

A cgroup limit of 1100 MB (`systemd-run --scope -p MemoryMax=1100M`) killed the run as decoding started, with or without `--vae`, though the same setup runs on Muse with about 1.1 GB free: the limit is not a faithful stand-in for Muse.

## SnapRef (2026-12-17, WSL2)

SnapRef v3 (`snapref_v3.safetensors`, the bf16 file) ported to sd-cli (the fork sepiablue-ai/stable-diffusion.cpp, branch `anima-snapref`, on `master-1239-786ac39`). The
measurements below used a local build of the same code with the same CMake options.
How it runs: the reference picture is shrunk to 0.25 megapixels (lanczos with antialiasing on the 8-bit picture, as
ComfyUI's lanczos does), encoded by the VAE (the mean, not a sample), and run once through the DiT at t = 0 with the
adapter's reference LoRA, its `cs` mode embedding added to the timestep embedding, and the empty caption as text. The
self-attention K/V of all 28 blocks are kept (F16, 1024 tokens: 224 MB). During sampling every self-attention of the
target reads [reference K/V; its own K/V] and the target LoRA is on. The negative branch (only with CFG) has the target
LoRA and no reference, as in the ComfyUI node at fidelity 1. Both LoRAs are held as Q8_0 by default
(`--snapref-lora-type`): the reference LoRA (164 MB) only for the reference pass, the target LoRA (30 MB) throughout.

### Same results as the ComfyUI node

ComfyUI (RTX 4070, `SnapRef` (Advanced) node: mode cs, ref_megapixels 0.25, strength 0, fidelity 1) against sd-cli on
the CPU (`--rng cpu`, `--snapref-lora-type f32`), both with anima-base v1.0 bf16, qwen_3_06b_base and qwen_image_vae;
512×512, 10 steps, euler / simple, CFG 1, seed 42, the same prompt and reference picture:

| Pair | Mean absolute difference | PSNR |
|---|---|---|
| ComfyUI vs sd-cli, without SnapRef | 2.59 | 34.6 dB |
| ComfyUI vs sd-cli, with SnapRef | 2.45 | 35.1 dB |
| (ComfyUI with vs without SnapRef) | 35.19 | 14.5 dB |

The reference pass alone, from the same latent: the K/V of blocks 0, 13 and 27 agree with the node's to a cosine
similarity of 0.99997 or more. Two differences found on the way and fixed: sd.cpp's lanczos resize has no antialiasing
by default (reference latent 12.7 % off ComfyUI's, the image visibly different) and its VAE encode samples the posterior
by default. With both fixed, the reference latent is 2.6 % off, the size of the GPU bf16 / CPU f32 difference.

With `--taesd` the reference is encoded by TAEHV, as everything else is: its latent is 7.7 % off the full VAE's, and the
images showed the same character (512×512, 4 steps). The full VAE would raise peak memory by about 640 MB, so TAEHV stays.

### Time and memory

The command in SKILL.md (`anima-q3.gguf`, 512×512, 4 steps, `-t 2`), Intel Core i3-12100F, the release build:

| | Total | Sampling | Of which the reference pass | VAE decode | Peak RSS (anonymous / file) |
|---|---|---|---|---|---|
| Without SnapRef | 78.7 s | 74.1 s | | 7.5 s | 1872 MB (1827 / 988) |
| With SnapRef | 115.6 s | 109.6 s | 23.9 s | 7.8 s | 1869 MB (1821 / 991) |

Each step is about 15 % slower (18.5 s → 21.5 s); the reference pass costs about one step plus loading. The peak comes
at decoding in both runs, so SnapRef's memory (K/V and target LoRA, about 255 MB during sampling) does not raise it.
Without `-r` and `--snapref`, the release build writes images identical to the bit to the upstream release.

On Muse's VM (2026-12-17, the release zip above, CPU busy, about 0.85 to 1.05 GB free), the same command with the
reference picture `docs/images/snapref_reference.png`: 269.9 s in total (reference pass 50.7 s, sampling 212.1 s,
decode 40.2 s) against 153.2 s without SnapRef (sampling 123.0 s, decode 26.6 s), 1.76 times as long. sd-cli warned
about host memory before running, but nothing was killed; the picture's character came through.

Other settings checked on WSL2 (`-t 8`): 512×768 with 8 steps, `--snapref-strength 1.5`, and a second character; all
kept the character of the picture with no breakdown.

## Q4 and the low-memory sd-cli (2026-12-22, WSL2)

Everything above was measured with the Q3 model. Intel Core i3-12100F, `-t 2`, 512×512, 4 steps.

The Q4 measured here is our own build, not the published Q4_K_M (1384 MB) that install.sh fetches, which has not been
measured. It was made from `anima-turbo-v1.1.safetensors` (circlestone-labs/Anima):

```sh
sd-cli -M convert --diffusion-model anima-turbo-v1.1.safetensors -o anima-q4-own.gguf --type q4_K \
  --tensor-type-rules 'llm_adapter\.=q8_0,adaln_modulation=q6_K'
```

| Model | Size | PSNR against the unquantized model (6 prompts, seed 42 / 1) |
|---|---|---|
| Q3_K_M (earlier) | 1022 MB | 12.30 / 12.23 dB |
| Q4_K, all layers | 1203 MB | 15.30 dB / not listed |
| Q4_K, LLM adapter Q8_0, adaLN Q6_K (used below) | 1316 MB | 16.65 / 16.07 dB |

What `patches/anima_lowmem.patch` does: the LLM adapter and the adaLN modulations are computed once before the first step
and their weights (309 MB) released; of the 945 MB of blocks, only those that do not fit in memory are streamed. Images
were identical, pixel for pixel, with and without it (4 steps, four prompts, one with a LoRA).

| Memory limit (disk 100 MB/s, no swap, one run each, up to decoding) | Q3, upstream sd-cli | Q4, low-memory sd-cli |
|---|---|---|
| 1000 MB: sampling / read from disk | 83.7 s / 4343 MB | 86.6 s / 2656 MB |
| 800 MB: sampling / read from disk | 84.7 s / 4343 MB | 84.4 s / 3293 MB |

| Peak RSS | Up to decoding | Decoding |
|---|---|---|
| Q3, upstream sd-cli | 1156 MiB | 1876 MiB |
| Q4, default | 1140 MiB | 1876 MiB |
| Q4, `SD_ANIMA_RAM_MB=800`, `--vae-tiling` | 984 MiB | 575 MiB |
| Q4, `SD_ANIMA_RAM_MB=500`, `--vae-tiling` | 730 MiB | 575 MiB |

Arms and hands: merged arms and a missing hand at seed 42 also came from the unquantized model. `--scheduler beta` alone
did not fix the merged arms; tags saying where the arms are did, for 8 of 8 seeds. A character LoRA at 0.6 lost its black
hair in 1 of 3 seeds with Q4 (0 of 3 unquantized), and in none at 1.0.

SnapRef with Q4 (the low-memory change is not active): peak RSS 2083 MiB, against 1869 MiB with Q3; the character of the
reference picture came through (one picture, one seed).

## Skipping the dropped frames in decoding (2026-12-23, WSL2)

TAEHV is a video decoder: for one image it makes 4 frames and drops the first 3. `patches/tae_skip_frames.patch` works
out which frames each layer needs for the frame that is kept, and computes only those. The decoding figures in the
sections above are from before this change.

Intel Core i3-12100F, a Q4 of anima-base v1.0 (not Turbo; decoding does not depend on the model), before → after:

| | VAE decode | Peak RSS while decoding |
|---|---|---|
| 512×512, `-t 2`, seed 1 | 7.79 s → 5.59 s | 1871 → 719 MiB |
| 512×512, `-t 2`, seed 2 | 7.85 s → 5.26 s | 1871 → 720 MiB |
| 512×512, `-t 4`, seed 42 | 5.34 s → 3.49 s | 1871 → 721 MiB |
| 512×768, `-t 2` | not timed alone | 2740 → 1012 MiB |
| 512×512, `-t 2`, `--vae-tiling` | not timed alone | 574 → 289 MiB |

One run each. The images were identical to the bit in all 8 pairs compared: the five above, 416×640, 512×512 with 4
steps, and 512×512 with a character LoRA. The peak of a whole 512×512 run is now the sampling (about 1140 MiB). Not
measured: Muse, SnapRef, and the published Q4_K_M.

## GGML_LLAMAFILE=ON (2026-12-23, WSL2)

ggml builds without its llamafile matrix kernels unless asked to, so the small F32 matrices of a LoRA and the decoder's
convolutions ran on plain dot products. The CPU backends are now built with `GGML_LLAMAFILE=ON`. Intel Core i3-12100F,
`-t 2`, 512×512, 1 step, a Q4 of anima-base v1.0, one run each, off → on:

| | Sampling | VAE decode |
|---|---|---|
| Without a LoRA, seed 11 | 20.74 s → 19.43 s | 5.32 s → 4.33 s |
| One LoRA, seed 11 | 21.86 s → 19.52 s | 5.31 s → 3.99 s |
| One LoRA, seed 12 | 22.86 s → 20.89 s | 5.41 s → 4.40 s |
| Two LoRAs, seed 12 | 26.26 s → 21.90 s | 5.44 s → 4.28 s |

The rounding order changes, so the images are not identical: PSNR 45.8 dB without a LoRA and 38.1 dB with one (4 steps,
seed 42). The visible difference was an eye outline moved by about a pixel. Not measured: Muse, SnapRef.

## 832×1216 (2026-12-23, WSL2)

Intel Core i3-12100F, `-t 2`, a Q4 of anima-base v1.0, one run each.

Attention grows with the square of the pixel count: about 15% of a step at 512×512 and 38% at 832×1216.
`patches/ggml_attention.patch` packs each head's K/V once instead of once per 64 query rows, and handles the leftover
rows and the maximum search with SIMD; `patches/modulate_simd.patch` does the same for the adaLN modulation. The images
are identical to the bit (512×512, 832×1216, and two stages).

| One step at 832×1216 | Time |
|---|---|
| Before | 97.0 s |
| K/V packed once, leftover rows | 88.7 s |
| + maximum search | 84.8 s |
| + modulation (measured as the second stage below) | 83.4 s |

At 512×512 the difference is within the noise (19.4 s before, 18.3 to 20.0 s after). The AVX-512 code, which Muse uses,
ran there without trouble (see the last section); its gain was not measured.

Two stages (`-W 416 -H 608 --steps 4 --hires --hires-width 832 --hires-height 1216 --hires-sigmas 0.8,0.0`): 171.4 s in
total (first stage 71.5 s, second 83.4 s, decode 14.8 s). Four full-size steps before these changes come to about 405 s
(4 × 97.0 + 15.6 s, not run as a whole). Quality was judged by eye on 3 prompts × 2 seeds, on a GPU with anima-base v1.0
and the Turbo LoRA v0.2: no breakdown of faces, hands or clothes, with slightly stronger lines and contrast than one
stage. The published Turbo Q4_K_M has not been checked.

Decoding 832×1216 takes 2.4 GB at its peak. `--vae-tiling` cuts the anonymous memory to about 0.65 GB but was 2.7 times
slower (17.2 s → 45.8 s, two runs at once); the image differs by at most 2 of 255 levels.

On Muse (2026-12-23, the published Q4_K_M, `--vae-tiling` with its default tiles): 205.8 s in total (first stage 72.9 s,
second 78.0 s, decode 52.1 s). One stage used to take about 7 minutes.

`--vae-tiling` cuts 832×1216 into 54 tiles of 256 px that overlap by half, so about 3.5 times the picture is decoded.
`--vae-tile-size 448 --vae-tile-overlap 0.15` makes 6 tiles, about 1.2 times. Against the untiled image (3 images, GPU):
PSNR 57.8 to 59.4 dB, at most 14 of 255 levels (default tiles: 58.3 to 58.9 dB, at most 4). Anonymous memory at decoding:
642 → 695 MiB. On the CPU the decode took 48.8 s → 18.4 s, but the first ran beside another job and the second mostly
alone. On Muse: 52.1 s → 24.0 s. At 512×512 the large tiles are the slower choice (WSL2, `-t 2`, two seeds): no tiling
3.9 / 4.4 s, default tiles 8.3 / 9.1 s, 448 px tiles 12.2 / 12.2 s.

## SnapRef, saved references (2026-12-23, WSL2)

`patches/snapref_cache.patch`: with `SD_SNAPREF_CACHE=<directory>`, the reference K/V are written to a file (235 MB for
1024 tokens) and mapped the next time. K is kept before RoPE, so that one file serves every image size and both stages.
The file is named after the picture's latent, the mode and the path, size, time and strength of the model, adapter and
LoRAs. The low-memory sampling now works with SnapRef too. Intel Core i3-12100F, `-t 2`, a Q4 of anima-base v1.0,
512×512, 2 steps, one run each:

| | Before | First image | Later images |
|---|---|---|---|
| Reading the reference | 25.5 s | 20.2 s | none |
| One step (the second) | 20.7 s | 19.2 s | 19.4 s |
| Total | 77.9 s | 68.0 s | 48.3 s |
| Peak RSS while sampling | 2073 MiB | 2034 MiB | 1389 MiB |

First, later, without a file, and with 16 of 28 blocks streamed: the same image to the bit. Against the version before,
44.2 dB (what is rounded to F16 changed). Together with two stages: one image checked, no breakdown. For Muse and
the published Turbo Q4_K_M, see the next section.

## Muse with the published Q4_K_M (2026-12-23)

`-t 2`, 4 steps (two stages: 4 + 1), one run each. "Free" is `available` in `free -m` just before the run.

| | sd-cli | Free | Sampling | Decode | Total |
|---|---|---|---|---|---|
| 512×512 | anima-lowmem-4 | 1100 MB | 74.2 s | 6.7 s | 83.7 s |
| 832×1216, two stages, 448 px tiles | anima-lowmem-4 | 1828 MB | 62.2 + 75.9 s | 24.0 s | 164.7 s |
| 512×512, SnapRef | anima-lowmem-4 | 1170 MB | 107.2 s (reference 30.6 s) | 6.2 s | 122.9 s |
| 512×512, SnapRef, another seed | anima-lowmem-4 | 1991 MB | 105.3 s (reference 26.0 s) | 6.3 s | 120.9 s |
| 512×512, SnapRef, first image | anima-lowmem-5 | 538 MB | 170.6 s (reference 38.7 s) | 10.5 s | 195.5 s |
| 512×512, SnapRef, next image, another seed | anima-lowmem-5 | not recorded | 133.1 s (reference read from its file) | 10.2 s | 157.6 s |
| 832×1216, two stages, 448 px tiles | anima-lowmem-5 | see below | 119.7 + 144.0 s | 42.3 s | 309.5 s |
| 512×512, a character LoRA | anima-lowmem-5 | see below | 143.3 s | 10.0 s | 157.6 s |
| 512×512, SnapRef, first image | anima-lowmem-5 | see below | 182.4 s (reference 40.5 s) | 10.5 s | 207.5 s |

In the last three runs 210 to 1035 MB were free. The VM was busier during the anima-lowmem-5 runs: at 512×512 decoding, which did not change between the versions, took 1.6 times
as long. So they show what the saved reference gains (38 s), not how the two versions compare. In the images of
the second, fifth and sixth rows the user found no breakdown or tile seams.
