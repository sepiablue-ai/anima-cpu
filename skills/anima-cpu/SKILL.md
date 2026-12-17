---
name: anima-cpu
description: Generate Anima illustrations on the CPU alone with stable-diffusion.cpp, on a Linux x86-64 machine without a GPU and with little free memory, such as Muse's VM (about 1.1 GB free). Covers setting it up, generating an image, writing prompts, converting and applying character LoRAs made with sd-scripts, and drawing the character of a reference picture without a LoRA (SnapRef). Use when given this repository, or asked to draw or generate an illustration with Anima, to draw with a given LoRA, or to draw the character in a given picture (Animaで描いて, イラストを生成して, このLoRAで描いて, この画像の子を描いて). Not for working on this repository's own code, or for generating on a GPU.
---

# Drawing with anima-cpu

anima-cpu turns a prompt into an Anima illustration with stable-diffusion.cpp's sd-cli, on the CPU alone. It needs about
1.2 to 1.9 GB of memory while it runs; run one sd-cli at a time.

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
else git clone -q --depth 1 https://github.com/sepiablue-ai/anima-cpu /home/hatch/anima-cpu; fi
bash /home/hatch/anima-cpu/install.sh
```

If you read this file from anywhere but the clone, read the clone's copy now. The first run downloads about 1.7 GB (a
few minutes); tell the user before it starts, and that your replies will be slow meanwhile. If it fails for lack of
network, go on as long as `bin/sd-cli` and the four model files are in `/home/hatch/anima/`.

## 2. Drawing

```sh
cd /home/hatch/anima
bin/sd-cli --diffusion-model anima-q3.gguf --llm qwen3-q4.gguf \
  --vae vae.safetensors --taesd taew.safetensors \
  --lora-model-dir loras --mmap --attn-type flash \
  -p "<prompt>" \
  -W 512 -H 512 --steps 4 --cfg-scale 1 --sampling-method euler -t 2 \
  -o outputs/<what it shows>.png
```

- **Time.** On Muse an image takes 1.5 to 2.5 minutes at 512×512 with 4 steps, and 3 to 7 minutes at 512×768 with 8
  steps; a LoRA makes it about 1.3 times longer. It depends on how busy the VM is. Before starting, tell the user the
  range, and that your replies will be slow until it finishes: you run on the same CPU.
- **Run it in the foreground and wait.** On Muse a process left in the background may stop when you end your turn.
- **Size.** 512×512 with 4 steps by default. For better quality, `-W 512 -H 768 --steps 8`. Never go below 512×512.
- `-t 2` is for Muse, where more threads run slower. Elsewhere leave `-t` out.
- The seed is 42 unless you give `-s N`: the same prompt gives the same image. For another take, `-s 1`, `-s 2`, ...
- Give the user the image, attached if the chat allows, and its path.

## 3. The prompt

- Anima reads danbooru-style tags and plain sentences. Start with `masterpiece, best quality, newest, absurdres`;
  `soft shading, glossy hair` give a modern anime look rather than cel animation.
- **The negative prompt (`-n`) does nothing** at `--cfg-scale 1`. Write what you want instead: for a modern look, add
  `newest` or `modern anime style`.
- Write what you want, never what you do not: "no ..." or "without ..." steers the image toward the word it names.

## 4. A character LoRA

A LoRA made with sd-scripts (keys `lora_unet_*` / `lora_te_*`, as ComfyUI reads them) must be converted once:

```sh
python3 /home/hatch/anima-cpu/tools/convert_lora.py <the LoRA>.safetensors /home/hatch/anima/loras/<name>.safetensors
```

- It must say `skipped 0`. Otherwise show the user the skipped keys; do not add to the script's mapping by guesswork.
- Then put `<lora:<name>:0.6>` and the LoRA's trigger word in the prompt. Ask the user for the trigger word, or find it
  in the file's `ss_tag_frequency` metadata.

## 5. A character from a picture, without a LoRA (SnapRef)

When the user gives a picture of a character and asks for that character in a new scene, use SnapRef: the
character (face, hair, eyes, outfit) and the look of the picture carry over, with no LoRA and no training.

- **Install it once:** `bash /home/hatch/anima-cpu/install.sh --snapref`. It adds an sd-cli with SnapRef in
  `bin-snapref/` and the SnapRef v3 adapter (about 800 MB, a few minutes); tell the user first. After that, section 1
  keeps it up to date.
- **The picture as it is.** Save it to `/home/hatch/anima/refs/` without changing it. sd-cli shrinks it itself to
  about 512×512 (0.25 megapixels, aspect kept, never enlarged). Do not crop, resize or retouch it; if it shows several
  people or the character is tiny in it, ask the user for another picture instead.
- **Run** `bin-snapref/sd-cli` instead of `bin/sd-cli`, with `-r refs/<picture> --snapref snapref_v3.safetensors`
  added to the command in section 2; keep everything else. Without a picture, keep using `bin/sd-cli`.
- **The prompt is the scene only:** `masterpiece, best quality, newest, absurdres, 1girl, solo,` then framing, pose,
  place and light. Leave out hair, eyes and clothes: they come from the picture, and a tag that disagrees with it
  pulls the other way. Write clothes only when the user asks for other ones.
- **Time:** 1.5 to 1.8 times as long as without a picture: on Muse, 512×512 with 4 steps took about 4.5 minutes
  while the VM was busy (2.5 minutes without the picture). Tell the user before starting.
- `--snapref-strength 1.5` follows the picture more closely, `0.7` the prompt more (default 1, range 0 to 2).
  `--snapref-mode char` takes only the character and leaves the art style to the model and the prompt.
- One picture of one character. Do not add a character LoRA on top. Two characters in one picture are not supported.

## 6. When something is wrong

- `Killed`, or it stops partway: memory ran out. Check that no other sd-cli is running and go back to 512×512. If
  `free -m` shows well under 2 GB `available`, add `--vae-tiling`: it uses about 700 MB less but decodes slower, so
  leave it out otherwise.
- Slower than the times above: the VM is busy. Changing the settings will not help.
- `libgomp.so.1` is missing: ask the user to run `sudo apt install libgomp1`; do not install it yourself.
- `SHA256 mismatch`: run install.sh again. If it happens again, report it to the user; never edit the hashes.
- Soft lines are expected from the Q3 model and the tiny VAE; say so.

Anima is under the CircleStone Labs Non-Commercial License: the model and its derivatives, LoRAs included, and the
SnapRef adapter are for non-commercial use; the images may be used commercially. The measurements behind these
settings are in `docs/benchmarks.md`.
