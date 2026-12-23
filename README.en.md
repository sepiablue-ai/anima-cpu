# anima-cpu

[日本語](README.md) | English

**Version: v1.1** ([changes](#changes); not related to the number of the model, Anima Turbo v1.1)

Steps and scripts for generating Anima illustrations on a CPU-only machine without a GPU (such as a Muse VM with about 1.1 GB of free memory).

This is an unofficial project, not affiliated with Anima's developer (CircleStone Labs), stable-diffusion.cpp or SnapRef.

## What it does

- Generates Anima illustrations on the CPU alone with stable-diffusion.cpp (sd-cli) and a minimal set of models
- Measured on a Muse VM (2026-12-23, the current Q4 model, one run each). Muse's CPUs are shared, so times vary by nearly 2× with the load:

  | Setting | CPU idle | CPU busy |
  |---|---|---|
  | 512×512, 4 steps | 1 min 24 s | not measured |
  | 512×512 with a character LoRA | not measured | 2 min 38 s |
  | 832×1216, two stages | 2 min 45 s | 5 min 10 s |
  | 512×512 with a reference picture (SnapRef), first image | not measured | 3 min 15 s to 3 min 28 s |
  | 512×512 with a reference picture (SnapRef), next image of the same picture | not measured | 2 min 38 s |

  The idle times were measured with the previous sd-cli (anima-lowmem-4), the busy ones with the current one (anima-lowmem-5).
  - A character LoRA used to make it about 1.3 times longer; with the current sd-cli it adds almost nothing (measured on WSL2; the difference was not measured on Muse). Little free memory slows decoding down
  - Large images such as 832×1216 take about 40% of the time in two stages: drawn at half size, then enlarged and finished (measured on Muse: about 7 min → 2 min 45 s). The composition differs for the same seed
  - The measurements and the reasons for the settings are in [docs/benchmarks.md](docs/benchmarks.md)
- Converts character LoRAs in sd-scripts format to the sd.cpp format so they can be applied (`tools/convert_lora.py`; see SKILL.md)
- **Draws the character of one reference picture, without a LoRA** ([SnapRef](https://github.com/ArcAnima/SnapRef) v3, ported to sd.cpp: `-r picture --snapref snapref_v3.safetensors`). From the second image of the same picture on, what was read from it is reused, which takes less time (measured on Muse: 3 min 15 s → 2 min 38 s)

## From Q3 to Q4 (measured on WSL2, 2026-12-22)

**The Q4 figures in this section are from our own Q4 build (1316 MB).** install.sh fetches the published Q4_K_M (1384 MB), which is quantized differently; the items in this table have not been measured for it (for its time on Muse, see the table above).

| | Before (Q3) | Now (Q4 + low-memory sd-cli) |
|---|---|---|
| Closeness to the unquantized model (PSNR, mean of 6 prompts) | 12.3 dB | 16.7 dB |
| Peak memory | 1876 MiB | about 1140 MiB (while sampling; about 720 MiB while decoding) |
| Sampling (memory limit 1000 MB / 800 MB) | 83.7 s / 84.7 s | 86.6 s / 84.4 s |

- The model is about 290 MB larger (the published one about 360 MB), but weights needed only once are released first and only what does not fit in free memory is streamed from the disk, so sampling memory and time stay about the same.
- Decoding skips the frames it would throw away and takes about 30% less time (7.8 s → 5.4 s on WSL2). The images do not change.
- Arms and hands can still break. The unquantized model does it too.
- The pixels are exactly as sd-cli wrote them; only the generation info embedded in the PNG was removed.

## Examples (earlier Q3, measured on Muse, 2026-12-13)

<img src="docs/images/muse_512x512_4step.png" width="384" alt="An example">

- 512×512, 4 steps, `--cfg-scale 1`, euler, `-t 2`: 149.9 s (sampling 122.6 s, decode 24.4 s), while Muse's CPU was busy.
- With a character LoRA under the same conditions: 198.1 s (sampling 168.0 s, decode 24.6 s), about 1.3 times longer.
- The pixels are exactly as sd-cli wrote them (no resizing or retouching); only the generation info sd-cli embeds in the PNG (the prompt and so on) was removed.

## A character from a reference picture (SnapRef, earlier Q3, measured on WSL2, 2026-12-17)

<img src="docs/images/snapref_reference.png" width="256" alt="Reference picture"> <img src="docs/images/wsl_snapref_512x512_4step.png" width="256" alt="With SnapRef"> <img src="docs/images/wsl_nosnapref_512x512_4step.png" width="256" alt="Without SnapRef">

From left: the reference picture, with SnapRef, without SnapRef (same prompt and seed). The prompt names no hair, eyes or clothes, only the scene (`1girl, solo, upper body, sitting at a cafe table, holding a coffee cup, ...`).

- 512×512, 4 steps, `--cfg-scale 1`, euler, `-t 2` (Intel Core i3-12100F, WSL2): 78.7 s without SnapRef, 115.6 s with it (23.9 s of which is the reference pass).
- sd-cli shrinks the reference picture to about 512×512 (0.25 megapixels, aspect kept, never enlarged).
- The port gives the same results as the official SnapRef node for ComfyUI: with the same model and seed, ComfyUI and sd.cpp differ as little as they do without SnapRef (PSNR 35.1 dB). Details in [docs/benchmarks.md](docs/benchmarks.md).
- The pixels are exactly as sd-cli wrote them; only the generation info embedded in the PNG was removed.

## Installation

For Linux x86_64. Requires `curl`, `sha256sum`, and either `unzip` or `python3` to extract the zip.

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- Puts sd-cli (in `bin-lowmem/`) and the models in `~/anima/` (change with the `ANIMA_HOME` environment variable). About 2 GB in total. An earlier `bin/`, `bin-snapref/` and `anima-q3.gguf` are left alone.
- Files in the repository's `assets/` are used instead of being downloaded (with the same SHA256 check).
- Checks the SHA256 of every file. Safe to run any number of times: files already in place are not downloaded again, and an interrupted download resumes where it stopped.
- sd-cli needs `libgomp.so.1`. Where it is missing, install.sh stops; install it with `sudo apt install libgomp1` or similar.
- To draw a character from a reference picture (SnapRef), run `bash ~/anima-cpu/install.sh --snapref` once: it adds the SnapRef v3 adapter (764 MB). Without `--snapref` nothing is added and everything stays as before.

### What install.sh does

So that you can check it before running it:

- **Downloads:** the release of the sd.cpp fork (the sd-cli zip), three Hugging Face repositories (Q4 model, text encoder and VAE), and madebyollin/taehv on GitHub (the tiny VAE). With `--snapref`, also SnapRef v3 on Hugging Face. See the Contents table below.
- **Checks:** every file is compared with the SHA256 written in install.sh before it is put in place, and is not put in place if it does not match.
- **Writes to:** `~/anima/` only (change it with `ANIMA_HOME`). It does not use sudo.
- **Runs:** the extracted sd-cli once with `--version`, to check that it starts.

## Generating

After installing, the steps are in [skills/anima-cpu/SKILL.md](skills/anima-cpu/SKILL.md): command examples and converting LoRAs. It is also in the format of a skill for agents such as Claude.

## Notes for Muse

- **Muse's chat replies slow down while installing and while generating.** Muse's VM has shared CPUs (worth about 1.5 cores), and the agent itself runs on the same VM's CPU and memory. Installing takes a few minutes and each image about 1.5 to 7 minutes; expect the chat to respond sluggishly meanwhile.
- Generate one image at a time, in the foreground (two at once run out of memory and get killed).

## Contents (models are not bundled)

The model files are not part of this repository. install.sh fetches them from the sources below (Anima and Qwen3 are GGUF quantizations by third parties).

| Saved as | What | Source |
|---|---|---|
| `anima-q4.gguf` | Anima Turbo v1.1 Q4_K_M (about 1.4 GB) | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S (about 366 MB, text encoder) | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae (243 MB) | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1 (22 MB, tiny VAE; VAE decode 179 s → 27 s) | madebyollin/taehv (GitHub) |
| `snapref_v3.safetensors` | SnapRef v3 adapter (764 MB, only with `--snapref`) | 0ppxnhximxr/snapref-v3 |
| `bin-lowmem/` | stable-diffusion.cpp `master-1239-786ac39` with SnapRef and the low-memory change, Linux x86_64 CPU build (below) | sepiablue-ai/stable-diffusion.cpp (fork) |

### The sd-cli in bin-lowmem/

[sepiablue-ai/stable-diffusion.cpp](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-snapref) (branch `anima-snapref`, c449be7), which has SnapRef ported to it, with [patches/anima_lowmem.patch](patches/anima_lowmem.patch) (low memory), [patches/tae_skip_frames.patch](patches/tae_skip_frames.patch) (less work in decoding), [patches/modulate_simd.patch](patches/modulate_simd.patch) and [patches/ggml_attention.patch](patches/ggml_attention.patch) (less work in sampling; apply the latter inside `ggml`), and [patches/snapref_cache.patch](patches/snapref_cache.patch) (saves and reuses what SnapRef reads from the picture; apply it last) applied and built with the CMake options of the upstream Linux release plus `GGML_LLAMAFILE=ON` (faster LoRAs and decoding; the rounding order changes, so images differ very slightly from earlier builds). None of the patches alters the images (with SnapRef, rounding makes a very slight difference). `SD_ANIMA_LOWMEM=0` turns the low-memory change off, and `SD_ANIMA_RAM_MB=N` sets the memory for the weights (default: available memory − 300 MB). With SnapRef the peak memory is 2034 MiB for the first image of a picture and 1389 MiB for later ones (512×512, WSL2).

## License

The files in this repository (scripts and documentation) are under the [MIT License](LICENSE). It covers only the files in this repository: the models and stable-diffusion.cpp that install.sh downloads are under the licenses of their own sources.

The sd-cli in `bin-lowmem/` is a fork of stable-diffusion.cpp (MIT License) that includes code ported from SnapRef (Apache-2.0); the license notices are in the fork and in its zip. The SnapRef v3 adapter is under the same CircleStone Labs Non-Commercial License as Anima.

`anima-q4.gguf` is a version of Anima Turbo v1.1 modified (quantized) by a third party and not an official product.

Anima is under the CircleStone Labs Non-Commercial License. The model and its derivatives (including LoRAs) are for non-commercial use only. A LoRA converted with `tools/convert_lora.py` is a derivative of the original LoRA, so it is also for non-commercial use only. The generated images (Outputs) themselves are stated to be usable commercially. See the official model card and LICENSE for details.

## Status

- **Muse's VM (2026-12-23, the published Q4_K_M):** 512×512, 832×1216 in two stages, a character LoRA, and SnapRef (saving and reusing what was read from the picture) were checked.
- **WSL2 (Ubuntu 24.04):** the same, with a Q4 of Anima base.

## Changes

### v1.1 (2026-12-23)

- Q4 model instead of Q3
- A low-memory sd-cli that adapts to the free memory
- Faster sampling, decoding and LoRAs
- Two-stage generation for large images such as 832×1216 in less time
- SnapRef saves what it reads from a reference picture and reuses it (the 5 used last are kept)

### v1.0 (2026-12-17)

- Generation with the Q3 model, converting and applying character LoRAs, SnapRef (the character of a reference picture without a LoRA)
