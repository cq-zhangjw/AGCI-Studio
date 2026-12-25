"""把 diffusers/PEFT 命名的 LoRA 权重转成 sd.cpp 能识别的命名。

sd.cpp 在 src/model/adapter/lora.hpp 里按 `lora.<model_tensor_name>.lora_down`
和 `lora.<model_tensor_name>.lora_up` 查找权重，而 DiffSynth/PEFT 存的是
`<module>.lora_A.default.weight` / `<module>.lora_B.default.weight`。

只重命名 safetensors header 的 key，按原偏移复制数据区，不做数值转换。

用法：
    python tools/convert_lora_keys.py <输入> <输出> [--style sdcpp|peft]
"""

import argparse
import json
import struct

_A_SUFFIXES = (".lora_A.default.weight", ".lora_A.weight")
_B_SUFFIXES = (".lora_B.default.weight", ".lora_B.weight")


def _strip(name: str):
    """返回 (module, kind)，kind 为 'down' / 'up' / None。"""
    for suffix in _A_SUFFIXES:
        if name.endswith(suffix):
            return name[: -len(suffix)], "down"
    for suffix in _B_SUFFIXES:
        if name.endswith(suffix):
            return name[: -len(suffix)], "up"
    return name, None


def to_sdcpp(name: str) -> str:
    module, kind = _strip(name)
    if kind is None:
        return name
    return f"lora.{module}.weight.lora_{kind}"


def to_peft(name: str) -> str:
    """把已经是 sd.cpp 风格的键退回 lora_A/lora_B 形式。"""
    if name.startswith("lora.") and name.endswith(".lora_down"):
        return name[len("lora.") : -len(".lora_down")] + ".lora_A.weight"
    if name.startswith("lora.") and name.endswith(".lora_up"):
        return name[len("lora.") : -len(".lora_up")] + ".lora_B.weight"
    return name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("src")
    parser.add_argument("dst")
    parser.add_argument("--style", choices=["sdcpp", "peft"], default="sdcpp")
    args = parser.parse_args()

    with open(args.src, "rb") as f:
        header_len = struct.unpack("<Q", f.read(8))[0]
        header = json.loads(f.read(header_len))
        data = f.read()

    mapper = to_sdcpp if args.style == "sdcpp" else to_peft
    new_header = {}
    changed = 0
    for key, value in header.items():
        if key == "__metadata__":
            new_header[key] = value
            continue
        new_key = mapper(key)
        if new_key != key:
            changed += 1
        new_header[new_key] = value

    encoded = json.dumps(new_header, separators=(",", ":")).encode("utf-8")
    with open(args.dst, "wb") as f:
        f.write(struct.pack("<Q", len(encoded)))
        f.write(encoded)
        f.write(data)
    print(f"style={args.style} renamed {changed} / {len(header)} keys -> {args.dst}")


if __name__ == "__main__":
    main()
