---
name: anima-cpu
description: Generate Anima illustrations on the CPU alone with stable-diffusion.cpp, on a Linux x86-64 machine without a GPU and with little free memory, such as Muse's VM (about 1.1 GB free). Covers setting it up, generating an image, writing prompts, and converting and applying character LoRAs made with sd-scripts. Use when given this repository, or asked to draw or generate an illustration with Anima, or to draw with a given LoRA (Animaで描いて, イラストを生成して, このLoRAで描いて). Not for working on this repository's own code, or for generating on a GPU.
---

# Generating Anima illustrations with anima-cpu

How to generate Anima illustrations on a CPU-only, low-memory machine. Measured on: Muse's VM (7.8 GB RAM, about 1.1 GB free, AVX-512, 4 vCPUs that behave like about 1.5 cores).

The user says what to draw and, perhaps, which LoRA to use. Everything else is yours: they need not name files, models or options.
The paths below are relative to `$HOME`. On Muse, only `/home/hatch` survives a replaced VM, so check that `$HOME` is `/home/hatch` before using them.

| What | Where |
|---|---|
| this repository (the skill and the conversion script) | `~/anima-cpu/` |
| sd-cli and the models | `~/anima/bin/`, `~/anima/*.gguf` / `*.safetensors` |
| the images you make | `~/anima/outputs/`, named after what they show, never overwriting a file |
| converted LoRAs | `~/anima/loras/` |

## 1. Set up, every time

This brings back what a replaced VM lost and picks up changes to the repository. It takes a few seconds when everything is in place.

```sh
if [ -d ~/anima-cpu/.git ]; then git -C ~/anima-cpu pull -q --ff-only
else git clone -q --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu; fi
bash ~/anima-cpu/install.sh
```

- The first run downloads about 1.7 GB of sd-cli and models (a few minutes). Tell the user before it starts.
- install.sh checks the SHA256 of every file. If it is cut off, run it again; it resumes where it stopped.
- If it stops saying `libgomp.so.1` is missing, ask the user to run `sudo apt install libgomp1`. Do not install it yourself.
- If it fails for lack of network, go on as long as `~/anima/bin/sd-cli` and the four model files are there.

## 2. Generating

```sh
cd ~/anima
bin/sd-cli --diffusion-model anima-q3.gguf --llm qwen3-q4.gguf \
  --vae vae.safetensors --taesd taew.safetensors \
  --lora-model-dir loras --mmap --attn-type flash \
  -p "<prompt>" \
  -W 512 -H 512 --steps 4 --cfg-scale 1 --sampling-method euler -t 2 \
  -o outputs/<a name that says what it shows>.png
```

- **Run it in the foreground and wait for it to finish.** On Muse, a process left in the background may stop when you end your turn.
- **Run one process at a time.** Two at once run out of memory and get killed.
- `-t 2` is for Muse: its cores are shared, and 4 threads run slower. Elsewhere leave `-t` out, or set it to the number of physical cores.
- Without `-s`, the seed is always 42, so the same prompt gives the same image. For another image, give `-s 1`, `-s 2`, and so on.
- If a file of that name is already in `outputs/`, choose another name; never overwrite. When it is done, give the user the image file and its path.

### Size and steps (measured on Muse)

Muse's CPUs are shared, so the same command takes about 1.5× longer when the VM is busy. Before starting, tell the user the range, for example "about 1.5 to 2.5 minutes", and that your chat replies will be slow until it finishes: you run on the same VM's CPU and memory. The same goes for install.sh on its first run.

| Setting | CPU idle | CPU busy |
|---|---|---|
| 512×512, 4 steps | 1 min 32 s | about 2 min 25 s |
| 512×768, 8 steps | about 3 min (2 min 42 s with `--cache-mode easycache`) | about 7 min (with 385 MB free memory) |
| 512×768, 10 steps | 5 min 7 s | not measured |

- Anima Turbo's official recommendation is 8 to 12 steps. 4 steps is outside it, but the images did not break down in our tests. For better quality, use 512×768 with 8 steps.
- At 4 steps, `--cache-mode` makes little difference.
- Do not go below 512×512 (the lower limit for quality).
- Do not use `--conv-direct` (formerly `--diffusion-conv-direct` / `--vae-conv-direct`): it was slower in our tests (1 min 39 s vs 1 min 32 s).
- A slow run is usually the VM, not the setup: under the same conditions an older sd.cpp build (`da52b0f`) and the pinned build (`master-1239-786ac39`) took 145.9 s and 144.6 s.

## 3. Prompts

Anima reads both danbooru-style tags and plain sentences.

- The quality tags `masterpiece, best quality, newest, absurdres` and shading tags such as `soft shading, glossy hair` turn a cel-animation look into a modern anime look.
- **The negative prompt (`-n`) has no effect.** With `--cfg-scale 1` (the value Turbo is made for), classifier-free guidance leaves the negative prompt out of the result. Instead of naming what to avoid, write what you want in the prompt (for example, to avoid an old-fashioned look, add `newest` or `modern anime style`).
- Do not phrase things as negations such as "no ..." or "without ...": the negated word itself steers the image toward it.

## 4. Character LoRAs (sd-scripts format → sd.cpp format)

ComfyUI reads the sd-scripts format (`lora_unet_*` / `lora_te_*`), but sd.cpp does not. Rewrite only the key names:

```sh
python3 ~/anima-cpu/tools/convert_lora.py <original LoRA>.safetensors ~/anima/loras/<name>.safetensors
```

- Check that it reports `skipped 0`. If not, show the user the key names it lists and decide together; do not guess new entries for the mapping.
- The mapping: the DiT's `lora_unet_blocks_N_*` → `diffusion_model.blocks.N.*`, and the text encoder's `lora_te_layers_N_*` → `text_encoders.llm.model.layers.N.*`. The alpha tensors are kept. Without the text encoder part, the character turns into someone else.
- To use it, put `<lora:<name>:0.6>` and the LoRA's trigger word in the prompt. Ask the user for the trigger word, or look it up in the LoRA's training metadata (`ss_tag_frequency`).
- Measured: a character LoRA (about 132 MB, rank 16) had all 1428 tensors (DiT 840 + TE 588) converted and applied.

## 5. When something is wrong

- It ends with `Killed`, or stops partway: out of memory. Check that no other sd-cli is running, and go back to 512×512. Do not use the Q4 model (about 1.2 GB): it ran out of memory at 832×1216 and took over 12 minutes even at 512×768.
- Little free memory (`free -m` shows `available` well under 2 GB), or a run killed while decoding: add `--vae-tiling`. It decodes in 256×256 tiles and lowers peak memory by about 680 MB (1831 MB → 1152 MB at 512×512), with no visible seams in our tests. Decoding gets slower (25.7 s → 41.0 s at 512×512), so leave it out when memory is enough.
- `SHA256 mismatch`: run install.sh once more (the damaged download was removed). If it happens again, the file at the source may have changed. Do not edit the hashes yourself; report it to the user.
- Soft lines: this comes from Q3 quantization and the tiny VAE (TAEHV), and the Turbo base model's style also differs. Tell the user this is expected.

## License

Anima is under the CircleStone Labs Non-Commercial License. The model and its derivatives (including LoRAs) are for non-commercial use only; the generated images are stated to be usable commercially. See the official model card for details.
