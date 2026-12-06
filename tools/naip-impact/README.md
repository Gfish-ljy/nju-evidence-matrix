# NAIP v1 论文影响力评分

给一篇论文的标题和摘要，用 AAAI 2025 论文《From Words to Worth》发布的 NAIP v1 权重预测归一化学术影响力。输出 JSON，`impact_score` 在 0 到 1 之间，`raw_logit` 是模型打分层的原始输出。分数用于比较模型对论文影响力的预测，引用次数需要从文献索引单独查询。

## 1. 安装

建议使用 Python 3.11–3.13 的独立环境。在仓库根目录运行：

```bash
cd tools/naip-impact
python -m venv .venv
source .venv/bin/activate
```

Apple 芯片 Mac 使用 Apple GPU：

```bash
python -m pip install 'mlx-lm==0.32.2' 'mlx==0.32.4' 'safetensors==0.8.0' 'tokenizers==0.22.2' 'huggingface-hub[cli]==0.36.2'
```

CPU 或 NVIDIA CUDA 使用 PyTorch。CUDA 环境请按驱动选择对应的 PyTorch 安装包：

```bash
python -m pip install torch 'transformers==4.57.6' 'peft==0.18.1' 'bitsandbytes==0.50.2' 'accelerate==1.15.0' 'huggingface-hub[cli]==0.36.2'
```

## 2. 获取权重

使用作者的 NAIP v1 快照。权重约 8 GB，另需模型加载内存。若已有同版权重，直接把目录传给 `--weights`。

```bash
huggingface-cli download ssocean/NAIP \
  --revision 84ac25d37f51f7565d36895376803ed838f409bd \
  --include '*.json' '*.safetensors' --local-dir ./weights/naip-v1
```

## 3. 给论文打分

将实际标题和摘要作为参数传入，或把摘要保存到文本文件：

```bash
python score.py --weights ./weights/naip-v1 \
  --title '替换为论文标题' --abstract-file ./abstract.txt
```

也可传入 UTF-8 JSON 文件：

```json
{
  "title": "替换为论文标题",
  "abstract": "替换为论文摘要"
}
```

```bash
python score.py --weights ./weights/naip-v1 --paper ./paper.json
```

默认在 Apple 芯片 Mac 上使用 MLX，其他系统使用 CPU。可用 `--backend cpu`、`--backend cuda` 或 `--backend mlx` 显式选择。结果可以重定向保存：

```bash
python score.py --weights ./weights/naip-v1 --paper ./paper.json > score.json
```

模型按原复现的提示格式读取标题和摘要，输入最多 1,024 token。CPU/CUDA 路径使用发布的 8-bit 权重，MLX 路径将线性层转换为 4-bit，并使用同一 LoRA 和打分层。对多篇论文做横向比较时，建议统一使用同一个后端及权重版本。下载后，推理在本机进行。

[AAAI 论文](https://doi.org/10.1609/aaai.v39i1.32106) · [作者代码](https://github.com/ssocean/NAIP) · [模型权重](https://huggingface.co/ssocean/NAIP)
