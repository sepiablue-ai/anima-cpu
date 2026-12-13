#!/usr/bin/env python3
"""Convert an Anima LoRA from the sd-scripts format to the format stable-diffusion.cpp reads.

ComfyUI reads the sd-scripts keys (lora_unet_* / lora_te_*), but sd.cpp does not,
so this rewrites the key names only. Tensor data is copied as is (no requantization).
The alpha tensors are kept. Dropping the text encoder (TE) part changes the character.

usage: python3 convert_lora.py input.safetensors output.safetensors
needs: the Python standard library only
"""
import json, re, struct, sys

# sd-scripts module name -> sd.cpp module name
UNET_MODS = {
    "self_attn_q_proj": "self_attn.q_proj",
    "self_attn_k_proj": "self_attn.k_proj",
    "self_attn_v_proj": "self_attn.v_proj",
    "self_attn_output_proj": "self_attn.output_proj",
    "cross_attn_q_proj": "cross_attn.q_proj",
    "cross_attn_k_proj": "cross_attn.k_proj",
    "cross_attn_v_proj": "cross_attn.v_proj",
    "cross_attn_output_proj": "cross_attn.output_proj",
    "mlp_layer1": "mlp.layer1",
    "mlp_layer2": "mlp.layer2",
}
TE_MODS = {
    "self_attn_q_proj": "self_attn.q_proj",
    "self_attn_k_proj": "self_attn.k_proj",
    "self_attn_v_proj": "self_attn.v_proj",
    "self_attn_o_proj": "self_attn.o_proj",
    "mlp_gate_proj": "mlp.gate_proj",
    "mlp_up_proj": "mlp.up_proj",
    "mlp_down_proj": "mlp.down_proj",
}
SUFFIX = re.compile(r"\.(lora_down|lora_up)\.weight$|\.alpha$")

def convert_key(k):
    m = SUFFIX.search(k)
    if not m:
        return None
    suffix = m.group(0)
    core = k[: m.start()]
    u = re.match(r"lora_unet_blocks_(\d+)_(.+)$", core)
    if u and u.group(2) in UNET_MODS:
        return f"diffusion_model.blocks.{u.group(1)}.{UNET_MODS[u.group(2)]}{suffix}"
    t = re.match(r"lora_te_(?:text_model_encoder_)?layers_(\d+)_(.+)$", core)
    if not t:
        t = re.match(r"lora_te_model_layers_(\d+)_(.+)$", core)
    if t and t.group(2) in TE_MODS:
        return f"text_encoders.llm.model.layers.{t.group(1)}.{TE_MODS[t.group(2)]}{suffix}"
    return None

def main(src, dst):
    with open(src, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        header = json.loads(f.read(n))
        data_start = 8 + n
        meta = header.pop("__metadata__", None)
        out_header, blobs, skipped = {}, [], []
        offset = 0
        for k, info in header.items():
            nk = convert_key(k)
            if nk is None:
                skipped.append(k)
                continue
            a, b = info["data_offsets"]
            f.seek(data_start + a)
            blob = f.read(b - a)
            out_header[nk] = {"dtype": info["dtype"], "shape": info["shape"],
                              "data_offsets": [offset, offset + len(blob)]}
            blobs.append(blob)
            offset += len(blob)
    if meta:
        out_header["__metadata__"] = meta
    hj = json.dumps(out_header).encode()
    hj += b" " * (-(8 + len(hj)) % 8)  # pad so the data starts on an 8-byte boundary, as the safetensors library does
    with open(dst, "wb") as f:
        f.write(struct.pack("<Q", len(hj)))
        f.write(hj)
        for b in blobs:
            f.write(b)
    n_dit = sum(k.startswith("diffusion_model.") for k in out_header)
    n_te = sum(k.startswith("text_encoders.") for k in out_header)
    print(f"converted {len(blobs)} tensors (DiT {n_dit} + TE {n_te}), skipped {len(skipped)}")
    for k in skipped[:20]:
        print("  skipped:", k)

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
