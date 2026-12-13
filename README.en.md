# anima-cpu (working title)

[日本語](README.md) | English

An agent-oriented recipe repository for generating Anima illustrations on a CPU-only machine without a GPU (such as a Muse VM with about 1.1 GB of free memory).

> To agents: if you are given this repository and asked to generate an image, read `skills/anima-cpu/SKILL.md` and follow its steps.

## What it does

- Generates Anima illustrations on the CPU alone with stable-diffusion.cpp (sd-cli) and a minimal set of models
- Measured on a Muse VM (2026-12-13). Muse's CPUs are shared, so times vary by about 1.5× with the load:

  | Setting | CPU idle | CPU busy |
  |---|---|---|
  | 512×512, 4 steps | 1 min 32 s | about 2 min 25 s |
  | 512×768, 8 steps | about 3 min (2 min 42 s with caching) | about 7 min (with 385 MB free memory) |
  | 512×768, 10 steps | 5 min 7 s | not measured |

  - Under the same conditions, an older sd.cpp build (`da52b0f`) and the build install.sh pins (`master-1239-786ac39`) run at the same speed (145.9 s vs 144.6 s)
  - With little free memory, decoding slows down (25.7 s → 47.2 s at 512×512)
- Converts character LoRAs in sd-scripts format to the sd.cpp format so they can be applied (`tools/convert_lora.py`; see SKILL.md)

## Installation

For Linux x86_64. Requires `curl`, `sha256sum`, and either `unzip` or `python3` to extract the zip.

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- Puts sd-cli (in `bin/`) and the models in `~/anima/` (change with the `ANIMA_HOME` environment variable). About 1.7 GB in total.
- Checks the SHA256 of every file. Safe to run any number of times: files already in place are not downloaded again, and an interrupted download resumes where it stopped.
- sd-cli needs `libgomp.so.1`. Where it is missing, install.sh stops; install it with `sudo apt install libgomp1` or similar.

## Notes for Muse

- **Muse's chat replies slow down while installing and while generating.** Muse's VM has shared CPUs (worth about 1.5 cores), and the agent itself runs on the same VM's CPU and memory. Installing takes a few minutes and each image about 1.5 to 7 minutes; expect the chat to respond sluggishly meanwhile.
- Generate one image at a time, in the foreground (two at once run out of memory and get killed).

## Contents (models are not bundled)

The model files are not part of this repository. install.sh fetches them from the sources below (Anima Turbo and Qwen3 are GGUF quantizations by third parties).

| Saved as | What | Source |
|---|---|---|
| `anima-q3.gguf` | Anima Turbo v1.1 Q3_K_M (about 975 MB) | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S (about 366 MB, text encoder) | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae (243 MB) | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1 (22 MB, tiny VAE; VAE decode 179 s → 27 s) | madebyollin/taehv (GitHub) |
| `bin/` | stable-diffusion.cpp `master-1239-786ac39`, Linux x86_64 CPU build | leejet/stable-diffusion.cpp |

## License

The files in this repository (scripts and documentation) are under the [MIT License](LICENSE). It covers only the files in this repository: the models and stable-diffusion.cpp that install.sh downloads are under the licenses of their own sources.

Anima is under the CircleStone Labs Non-Commercial License. The model and its derivatives (including LoRAs) are for non-commercial use only. A LoRA converted with `tools/convert_lora.py` is a derivative of the original LoRA, so it is also for non-commercial use only. The generated images (Outputs) themselves are stated to be usable commercially. See the official model card and LICENSE for details.

## Status

Draft. The standard setup is the Anima Turbo Q3_K_M configuration above. (On 2026-12-13, a merged build with the 4-step distillation LoRA sorryhyun/anima-turbo-4step was measured; it was rejected for quality and the merged file was deleted.)
