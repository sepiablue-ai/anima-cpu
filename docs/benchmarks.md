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
