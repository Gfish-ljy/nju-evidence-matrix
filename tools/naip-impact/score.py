"""Predict normalized academic impact for one paper with NAIP v1."""

import argparse
from contextlib import ExitStack
import json
import math
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

MAX_TOKENS = 1024


def paper_prompt(title, abstract):
    return (
        f"Given a certain paper, Title: {title}\n Abstract: {abstract}. "
        "\n Predict its normalized academic impact (between 0 and 1):"
    )


def check_weights(directory):
    index = directory / "model.safetensors.index.json"
    if not index.is_file():
        raise ValueError(f"权重目录缺少 {index.name}")
    shards = set(json.loads(index.read_text(encoding="utf-8"))["weight_map"].values())
    required = shards | {
        "config.json", "adapter_config.json", "adapter_model.safetensors", "tokenizer.json",
        "tokenizer_config.json",
    }
    missing = sorted(name for name in required if not (directory / name).is_file())
    if missing:
        raise ValueError("权重目录缺少 " + ", ".join(missing))
    for name in shards | {"adapter_model.safetensors"}:
        with (directory / name).open("rb") as handle:
            if handle.read(8) == b"version ":
                raise ValueError(f"{name} 是 Git LFS 指针，请下载实际权重")


def score_torch(directory, prompt, backend):
    import torch
    from peft import PeftModel
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    device = "cuda:0" if backend == "cuda" else "cpu"
    if backend == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA 不可用，请检查 PyTorch 安装或选择 --backend cpu")
    if backend == "cpu":
        torch.set_num_threads(4)

    with TemporaryDirectory(prefix="naip-v1-base-") as staging:
        base_dir = Path(staging)
        for source in directory.iterdir():
            if source.is_file() and not source.name.startswith("adapter_"):
                (base_dir / source.name).symlink_to(source)
        tokenizer = AutoTokenizer.from_pretrained(base_dir, local_files_only=True)
        base = AutoModelForSequenceClassification.from_pretrained(
            base_dir, device_map={"": device}, local_files_only=True
        )
        model = PeftModel.from_pretrained(
            base, directory, device_map={"": device}, local_files_only=True
        ).eval()
        inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=MAX_TOKENS)
        with torch.inference_mode():
            logit = model(**inputs.to(device)).logits.float().reshape(-1).item()
    return logit


def score_mlx(directory, prompt):
    import mlx.core as mx
    import mlx.nn as nn
    from mlx_lm.models.llama import LlamaModel, ModelArgs
    from safetensors import safe_open
    from tokenizers import Tokenizer

    class LoRALinear(nn.Module):
        def __init__(self, base, a, b, scale):
            super().__init__()
            self.base = base
            self.a = a
            self.b = b
            self.scale = scale

        def __call__(self, x):
            return self.base(x) + ((x @ self.a.T) @ self.b.T) * self.scale


    def load_mlx_model(directory):
        config = json.loads((directory / "config.json").read_text())
        index = json.loads((directory / "model.safetensors.index.json").read_text())["weight_map"]
        adapter_config = json.loads((directory / "adapter_config.json").read_text())
        model = LlamaModel(ModelArgs.from_dict(config)).eval()
        nn.quantize(
            model, group_size=64, bits=4,
            class_predicate=lambda _, module: isinstance(module, nn.Linear),
        )

        parameters = []
        with ExitStack() as stack:
            shards = {
                name: stack.enter_context(safe_open(directory / name, framework="np"))
                for name in sorted(set(index.values()))
            }
            for key, name in index.items():
                if not key.startswith("model.") or key.endswith(".SCB"):
                    continue
                if key.endswith(".weight_format"):
                    if shards[name].get_tensor(key).item() != 0:
                        raise ValueError(f"Expected row-major bitsandbytes weights: {key}")
                    continue
                target = key.removeprefix("model.")
                tensor = mx.array(shards[name].get_tensor(key))
                scale_key = key.removesuffix(".weight") + ".SCB"
                if tensor.dtype == mx.int8:
                    scales = mx.array(shards[index[scale_key]].get_tensor(scale_key))
                    weights = (tensor.astype(mx.float32) * (scales[:, None] / 127)).astype(mx.float16)
                    packed = mx.quantize(weights, group_size=64, bits=4)
                    mx.eval(*packed)
                    prefix = target.removesuffix(".weight")
                    parameters.extend(zip(
                        [f"{prefix}.weight", f"{prefix}.scales", f"{prefix}.biases"], packed, strict=True
                    ))
                else:
                    mx.eval(tensor)
                    parameters.append((target, tensor))
            model.load_weights(parameters, strict=True)

            scale = adapter_config["lora_alpha"] / adapter_config["r"]
            adapter = stack.enter_context(safe_open(directory / "adapter_model.safetensors", framework="np"))
            for index, layer in enumerate(model.layers):
                for name in adapter_config["target_modules"]:
                    stem = f"base_model.model.model.layers.{index}.self_attn.{name}"
                    a = mx.array(adapter.get_tensor(f"{stem}.lora_A.weight"))
                    b = mx.array(adapter.get_tensor(f"{stem}.lora_B.weight"))
                    mx.eval(a, b)
                    setattr(layer.self_attn, name, LoRALinear(getattr(layer.self_attn, name), a, b, scale))
            head = mx.array(adapter.get_tensor("base_model.model.score.weight"))
            mx.eval(head)
        mx.clear_cache()
        return model, head

    tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=MAX_TOKENS)
    model, head = load_mlx_model(directory)
    tokens = mx.array([tokenizer.encode(prompt).ids])
    hidden = model(tokens)[0, -1]
    return (hidden @ head.T).astype(mx.float32).item()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True, help="NAIP v1 权重目录")
    parser.add_argument("--backend", choices=("auto", "cpu", "cuda", "mlx"), default="auto")
    parser.add_argument("--paper", type=Path, help="包含 title 和 abstract 的 JSON 文件")
    parser.add_argument("--title")
    abstracts = parser.add_mutually_exclusive_group()
    abstracts.add_argument("--abstract")
    abstracts.add_argument("--abstract-file", type=Path)
    args = parser.parse_args()

    try:
        if args.paper:
            if args.title is not None or args.abstract is not None or args.abstract_file:
                raise ValueError("--paper 与标题或摘要参数互斥")
            paper = json.loads(args.paper.read_text(encoding="utf-8-sig"))
            if not isinstance(paper, dict):
                raise ValueError("论文 JSON 必须是含 title、abstract 的对象")
            title, abstract = paper.get("title"), paper.get("abstract")
        else:
            title = args.title
            abstract = args.abstract_file.read_text(encoding="utf-8-sig") if args.abstract_file else args.abstract
        if not all(isinstance(value, str) and value.strip() for value in (title, abstract)):
            raise ValueError("请提供非空的标题和摘要")
        directory = args.weights.expanduser().resolve()
        check_weights(directory)
        backend = args.backend
        if backend == "auto":
            backend = "mlx" if platform.system()=="Darwin" and platform.machine()=="arm64" else "cpu"
        prompt = paper_prompt(title.strip(), abstract.strip())
        logit = score_mlx(directory, prompt) if backend == "mlx" else score_torch(directory, prompt, backend)
        if not math.isfinite(logit):
            raise ValueError("模型输出不是有限数值")
        z = math.exp(-abs(logit))
        score = 1 / (1 + z) if logit >= 0 else z / (1 + z)
    except (ValueError, OSError, ImportError, RuntimeError, KeyError, TypeError) as error:
        parser.exit(1, f"NAIP 推理失败：{error}\n")

    print(json.dumps({
        "title": title.strip(),
        "model": "NAIP v1",
        "backend": "mlx-4bit" if backend == "mlx" else backend + "-8bit",
        "raw_logit": logit,
        "impact_score": score,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
