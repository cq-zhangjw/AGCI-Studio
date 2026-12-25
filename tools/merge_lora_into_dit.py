"""把 PEFT 格式的 LoRA 合并进 diffusers 分片权重，输出单文件 safetensors。

在独立环境里跑（不要用项目 .venv），只需 torch / safetensors：

    .venv_merge\\Scripts\\python.exe tools\\merge_lora_into_dit.py ^
        --dit-dir merge_tmp\\moss_dit ^
        --lora models\\image\\moss-image-sft\\loras\\model-8steps-dmd2.safetensors ^
        --output merge_tmp\\moss_dit_merged.safetensors --scale 1.0

合并规则：W' = W + (B @ A) * scale，scale = alpha / rank；权重里没有 alpha 时按 1.0 处理。
"""

import argparse
import glob
import os

import torch
from safetensors.torch import load_file, save_file

_A = ".lora_A.default.weight"
_B = ".lora_B.default.weight"


def collect_lora(path: str):
    tensors = load_file(path, device="cpu")
    modules = {}
    for key, value in tensors.items():
        if key.endswith(_A):
            modules.setdefault(key[: -len(_A)], {})["down"] = value
        elif key.endswith(_B):
            modules.setdefault(key[: -len(_B)], {})["up"] = value
    return {m: v for m, v in modules.items() if "down" in v and "up" in v}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dit-dir", required=True)
    parser.add_argument("--lora", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--dtype", choices=["bf16", "f16", "f32"], default="bf16")
    args = parser.parse_args()

    torch_dtype = {"bf16": torch.bfloat16, "f16": torch.float16, "f32": torch.float32}[args.dtype]

    modules = collect_lora(args.lora)
    print(f"lora modules: {len(modules)}")

    state = {}
    for shard in sorted(glob.glob(os.path.join(args.dit_dir, "diffusion_pytorch_model-*.safetensors"))):
        print("loading", os.path.basename(shard), flush=True)
        state.update(load_file(shard, device="cpu"))

    merged = 0
    missing = []
    for name, parts in modules.items():
        key = name + ".weight"
        target = state.get(key)
        if target is None:
            missing.append(key)
            continue
        down = parts["down"].to(torch.float32)
        up = parts["up"].to(torch.float32)
        delta = up @ down
        state[key] = (target.to(torch.float32) + delta * args.scale).to(torch_dtype)
        merged += 1
        if merged % 50 == 0:
            print(f"merged {merged}/{len(modules)}", flush=True)

    print(f"merged {merged}, missing {len(missing)}")
    for key in missing[:10]:
        print("  missing", key)

    print("saving", args.output, flush=True)
    save_file(state, args.output, metadata={"format": "pt"})
    print("done", round(os.path.getsize(args.output) / 1e9, 2), "GB")


if __name__ == "__main__":
    main()
