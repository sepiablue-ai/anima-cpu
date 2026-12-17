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
