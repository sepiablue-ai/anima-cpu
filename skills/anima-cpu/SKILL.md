---
name: anima-cpu
description: Generate Anima illustrations on the CPU alone with stable-diffusion.cpp, on a Linux x86-64 machine without a GPU and with little free memory, such as Muse's VM (about 1.1 GB free). Covers setting it up, generating an image, converting and applying character LoRAs made with sd-scripts, and drawing the character of a reference picture without a LoRA (SnapRef). Use when given this repository, or asked to draw or generate an illustration with Anima, to draw with a given LoRA, or to draw the character in a given picture (Animaで描いて, イラストを生成して, このLoRAで描いて, この画像の子を描いて). Not for working on this repository's own code, or for generating on a GPU.
---

# Drawing with anima-cpu

anima-cpu turns a prompt into an Anima illustration with stable-diffusion.cpp's sd-cli, on the CPU alone. It needs about
1.2 to 1.4 GB of memory while it runs (up to about 2 GB with a LoRA or a reference picture); run one sd-cli at a time.

The user says what to draw and, perhaps, which LoRA or which picture of a character to use. Everything else is yours: they need not name files, models
or options. The paths below are Muse's, where only `/home/hatch` survives a replaced VM; elsewhere put `$HOME` in place
of `/home/hatch`.

| What | Where |
|---|---|
| this skill and its script | `/home/hatch/anima-cpu/` (a clone of the repository) |
| sd-cli and the models | `/home/hatch/anima/` |
| the images you make | `/home/hatch/anima/outputs/`, named after what they show, never overwriting a file |
| converted LoRAs | `/home/hatch/anima/loras/` |
| reference pictures the user gives you | `/home/hatch/anima/refs/`, as they are |

## 1. Set up, every time

A replaced VM loses what was outside `/home/hatch`, and the repository may have changed. Run this first; it takes a few
seconds when nothing changed:

```sh
if [ -d /home/hatch/anima-cpu/.git ]; then git -C /home/hatch/anima-cpu pull -q --ff-only
elif [ ! -f /home/hatch/anima-cpu/install.sh ]; then git clone -q --depth 1 https://github.com/sepiablue-ai/anima-cpu /home/hatch/anima-cpu; fi
bash /home/hatch/anima-cpu/install.sh
```

If you read this file from anywhere but the clone, read the clone's copy now. The first run fetches about 2 GB (a
few minutes; files in the repository's `assets/` are used without a download); tell the user before it starts, and
that your replies will be slow meanwhile. If it fails for lack of
network, go on as long as `bin-lowmem/sd-cli` and the four model files are in `/home/hatch/anima/`.
The installer ends with the version of anima-cpu, for when the user asks for it.

## 2. Drawing

```sh
cd /home/hatch/anima
bin-lowmem/sd-cli --diffusion-model anima-q4.gguf --llm qwen3-q4.gguf \
  --vae vae.safetensors --taesd taew.safetensors \
  --lora-model-dir loras --mmap --attn-type flash \
  -p "<prompt>" \
  -W 512 -H 512 --steps 4 --cfg-scale 1 --sampling-method euler --scheduler beta -t 2 \
  -o outputs/<what it shows>.png
```

- **Time.** On Muse, 512×512 with 4 steps takes about 1.5 minutes, up to about 2.5 when the VM is busy; 512×768 with 8
  steps 3 to 7 (measured with the earlier Q3 model). A LoRA added almost nothing on WSL2; on Muse,
  while busy, an image with one took 2 min 40 s. Before starting, tell the user the
  range, and that your replies will be slow until it finishes: you run on the same CPU.
- **Run it in the foreground and wait.** On Muse a process left in the background may stop when you end your turn.
- **Size.** 512×512 with 4 steps by default. For better quality, `-W 512 -H 768 --steps 8`. Never go below the pixel count of 512×512 (`-W 416 -H 640`, for a full body, is just above it).
- **Large images: two stages.** For anything of about 0.8 megapixels or more, such as 832×1216, do not sample all steps
  at full size. Replace `-W 512 -H 512 --steps 4` with:

  ```sh
  -W 416 -H 608 --steps 4 --hires --hires-width 832 --hires-height 1216 --hires-sigmas 0.8,0.0
  ```

  It draws 4 steps at half the width and height and finishes with 1 step at full size, in about 40% of the time on WSL2.
  For another size, give half of it to `-W` / `-H`, both multiples of 16, and stay near or above the pixel count of
  416×608. The composition differs from a one-stage image of the same seed. On Muse 832×1216 took about
  2 min 45 s with the tiling below, and 5 min 10 s when the VM was busy (one stage: about 7 minutes). Decoding 832×1216 needs about 2.4 GB; with less `available` in `free -m`, as on Muse,
  add `--vae-tiling --vae-tile-size 448 --vae-tile-overlap 0.15`. Use these tile options for
  large images only: at 512×512 they are slower than plain `--vae-tiling`. Works with SnapRef (section 4).
- **Memory.** sd-cli reads `MemAvailable` when it starts and, when the model does not fit, streams part of it from the
  disk. Do not start two sd-cli at once: they would keep each other's weights in memory.
- `-t 2` is for Muse, where more threads run slower. Elsewhere leave `-t` out.
- The seed is 42 unless you give `-s N`: the same prompt gives the same image. For another take, `-s 1`, `-s 2`, ...
- Give the user the image, attached if the chat allows, and its path. Never retouch it.

## 3. A character LoRA

A LoRA made with sd-scripts (keys `lora_unet_*` / `lora_te_*`, as ComfyUI reads them) must be converted once:

```sh
python3 /home/hatch/anima-cpu/tools/convert_lora.py <the LoRA>.safetensors /home/hatch/anima/loras/<name>.safetensors
```

- It must say `skipped 0`. Otherwise show the user the skipped keys; do not add to the script's mapping by guesswork.
- Then put `<lora:<name>:0.6>` and the LoRA's trigger word in the prompt. Ask the user for the trigger word, or find it
  in the file's `ss_tag_frequency` metadata.
- If the character drifts (another hair colour, say), use `1.0`.

## 4. A character from a picture, without a LoRA (SnapRef)

When the user gives a picture of a character and asks for that character in a new scene, use SnapRef: the
character (face, hair, eyes, outfit) and the look of the picture carry over, with no LoRA and no training.

- **Install it once:** `bash /home/hatch/anima-cpu/install.sh --snapref`. It adds the SnapRef v3
  adapter (764 MB, a few minutes); tell the user first. After that, section 1
  keeps it up to date.
- **The picture as it is.** Save it to `/home/hatch/anima/refs/` without changing it. sd-cli shrinks it itself to
  about 512×512 (0.25 megapixels, aspect kept, never enlarged). Do not crop, resize or retouch it; if it shows several
  people or the character is tiny in it, ask the user for another picture instead.
- **Run** `mkdir -p refs/cache`, then the command in section 2 with `SD_SNAPREF_CACHE=refs/cache` in front of it and
  `-r refs/<picture> --snapref snapref_v3.safetensors` added; keep everything else.
- **The first image of a picture is slower.** It saves what it read from the picture in `refs/cache` (about 235 MB each);
  later images reuse it, with any prompt, seed or size. Another model, LoRA, `--snapref-mode` or `--vae-tiling` setting
  makes a new file. install.sh keeps the 5 used last
  and deletes the others, so do not delete any yourself.
- **Time:** on Muse, while the VM was busy, 512×512 with 4 steps took 3 min 15 s to 3 min 30 s for the first image of a picture
  and 2 min 40 s for the next. Tell the user before starting.
- `--snapref-strength 1.5` follows the picture more closely, `0.7` the prompt more (default 1, range 0 to 2).
  `--snapref-mode char` takes only the character and leaves the art style to the model and the prompt.
- One picture of one character. Do not add a character LoRA on top. Two characters in one picture are not supported.

## 5. When something is wrong

- `Killed`, or it stops partway: memory ran out. Check that no other sd-cli is running and go back to 512×512. If
  it stops after `sample completed`, or `free -m` shows under 1 GB `available`, add `--vae-tiling`: decoding
  512×512 then takes about 0.3 GB instead of 0.7 GB but about twice as long, so leave it out otherwise. For large images
  use the tile options in section 2 instead.
- Slower than the times above: the VM is busy. Changing the settings will not help.
- `libgomp.so.1` is missing: ask the user to run `sudo apt install libgomp1`; do not install it yourself.
- `SHA256 mismatch`: run install.sh again. If it happens again, report it to the user; never edit the hashes.
- Soft lines are expected from 4 steps and the tiny VAE; say so.

Anima is under the CircleStone Labs Non-Commercial License: the model and its derivatives, LoRAs included, and the
SnapRef adapter are for non-commercial use; the images may be used commercially. The measurements behind these
settings are in `docs/benchmarks.md`.
