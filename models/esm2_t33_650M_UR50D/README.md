# ESM-2 650M 模型快照 / ESM-2 650M model snapshot

本目录是 `facebook/esm2_t33_650M_UR50D`（ESM-2，650M 参数）的 Hugging Face 官方快照，
随 DeepOGT 一同分发，用于 GPU 预测器的离线推理（无网络时也可运行）。

This directory is an unmodified Hugging Face snapshot of
`facebook/esm2_t33_650M_UR50D` (ESM-2, 650M parameters), distributed with DeepOGT for
offline inference by the GPU predictor.

## 基本信息 / Overview

| 项 / Item | 值 / Value |
| --- | --- |
| 模型 / Model | `facebook/esm2_t33_650M_UR50D` (ESM-2, 650M) |
| 用途 / Use | 蛋白语言模型嵌入 / protein language model embeddings |
| 许可 / License | MIT（见 `README_hf.md`，Hugging Face 官方模型卡 / official model card) |
| 总大小 / Size | 2.6 GB |
| 权重校验 / Weight checksum | `a08adabb949fa67ad3c14b509d04fd60368b35007b0095e3358f81200c4f4db0  model.safetensors` |

## 引用 / Citation

Lin Z, et al. *Evolutionary-scale prediction of atomic-level protein structure with a
language model*. **Science** 2023. doi:10.1126/science.ade2574 (PMID 36927031)

## 架构参数（读自 `config.json`）/ Architecture (from `config.json`)

| 参数 / Parameter | 值 / Value |
| --- | --- |
| `num_hidden_layers` | 33 |
| `hidden_size` | 1280 |
| `num_attention_heads` | 20 |
| `intermediate_size` | 5120 |
| `max_position_embeddings` | 1026（CLS + 最多 1024 残基 + EOS） |
| `vocab_size` | 33 |
| `position_embedding_type` | rotary |
| `torch_dtype` | float32 |
| `architectures` | `EsmForMaskedLM`（推理时以 `EsmModel` 加载、忽略 `lm_head` / loaded as `EsmModel`, `lm_head` ignored） |

## 目录内容 / Files

| 文件 / File | 说明 / Description |
| --- | --- |
| `model.safetensors` | 模型权重，2,609,506,392 B / model weights |
| `config.json` | 模型结构配置 / model configuration |
| `configuration.json` | 快照附带的架构标记 / architecture marker |
| `tokenizer_config.json`、`special_tokens_map.json`、`vocab.txt` | 分词器相关文件 / tokenizer files |
| `README.md` | 本说明 / this note |
| `README_hf.md` | Hugging Face 官方模型卡 / official model card |

## 使用方式 / Usage

DeepOGT 会在需要 GPU 预测器时从本目录本地加载模型（`local_files_only`），不会联网。

Keep this directory intact: file names and relative layout are required for loading.
DeepOGT loads the model locally from this directory (offline) when the GPU predictor is
selected; do not rename or move individual files.
