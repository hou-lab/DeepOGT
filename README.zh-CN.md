# DeepOGT v1.0.0

DeepOGT 从原核生物基因组组装序列（FASTA）预测**最适生长温度（OGT，°C）**。软件自动完成基因预测、RNA 检测、基因组组成统计和模型打分，无需手动注释。

这是 DeepOGT 的第一个正式 V1 版本。v1.0.0 移除了旧版依赖的压缩参考蛋白库和参考注释标签，模型只使用可从输入基因组直接计算的特征，因此发布包不再包含许可未清关的参考数据。

- 输入：单个 FASTA、gzip FASTA 或组装文件目录。
- 输出：每个组装的连续 OGT 预测值及质量字段。
- 支持 CPU 和单卡 NVIDIA GPU。
- 安装完成后预测可离线运行。
- 核心代码、训练脚本和模型资源以可审计的开放格式发布。

---

## 1. V1 主要变化

| 变化 | 说明 |
| --- | --- |
| 移除参考数据库 | 不再需要 `db/ref.dmnd`、DIAMOND 参考库或参考注释标签；Barrnap 仍依赖 DIAMOND 可执行文件 |
| 公开核心源码 | `_annotate.py`、`_core.py`、`_model.py`、`_pipeline.py` 随包提供 |
| 开放模型格式 | 模型以 gzip JSON 发布，不再使用密封二进制 |
| 修复输入处理 | sidecar 过滤、gzip 魔数识别、非递归/递归行为统一 |
| 修复 resume | 软件版本、模型和资源哈希变化时不再复用旧预测 |
| 修复安装契约 | `bin/deepogt` 缺失时仍可安装，生成后再次校验 |
| 补强自检 | `info --gpu` 验证投影和 GPU 打分 |
| 增加发布门禁 | 默认运行 CPU E2E；提供包清单、校验和签名工具 |

---

## 2. 精度与适用范围

主报告使用冻结的属级留出划分：10,204 个训练组装、2,548 个测试组装，训练集与测试集不共享属。V1 模型不使用参考注释特征，属级测试指标如下：

| 预测器 | RMSE（°C） | MAE（°C） | R² | RMSE 95% CI |
| --- | ---: | ---: | ---: | ---: |
| CPU | 4.067 | 2.721 | 0.809 | 3.872–4.254 |
| GPU | 3.357 | 2.300 | 0.870 | 3.193–3.513 |

其他冻结划分的 RMSE（°C）：

| 划分 | CPU | GPU |
| --- | ---: | ---: |
| random | 4.012 | 3.366 |
| genus_holdout | 4.067 | 3.357 |
| family_holdout | 4.315 | 3.414 |
| phylum_holdout | 4.989 | 4.635 |
| ani_holdout | 3.833 | 3.265 |

温度类别按项目统一口径：Psychrophile ≤15 °C；Mesophile (15, 45] °C；Thermophile (45, 80) °C；Hyperthermophile ≥80 °C。属级测试集分层结果：

| 类别 | n | CPU RMSE | GPU RMSE |
| --- | ---: | ---: | ---: |
| Psychrophile | 27 | 11.413 | 9.472 |
| Mesophile | 2,393 | 3.601 | 3.085 |
| Thermophile | 108 | 7.471 | 4.841 |
| Hyperthermophile | 20 | 8.864 | 7.013 |

**适用范围和限制：**

- 输出是连续 OGT 单点估计，不提供置信区间、概率分布或弃答机制。
- 嗜冷和超嗜热样本少、误差大，不能把整体 RMSE 当作所有类别的精度。
- 门级留出（phylum_holdout）性能明显下降，跨远缘谱系使用需谨慎。
- 高度碎片化组装、MAG、极小基因组和近缘菌株的不确定性更高。
- 本软件用于科研预测，不应用于临床、食品安全或工业控制的关键决策。

---

## 3. 系统要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Linux x86_64 |
| 内存 | 至少 2 GB/worker，建议 4 GB |
| 磁盘 | CPU 安装约 15 GB；GPU 安装约 25 GB |
| 安装工具 | Miniforge/Conda、Bash、`sha256sum`、`tar`、`gzip`、`gpg`（校验签名时） |
| 网络 | 安装阶段需要 Conda/PyPI 或完整缓存；预测阶段可离线 |
| GPU | NVIDIA，建议 ≥12 GB 显存，CUDA 12.4 兼容驱动 |
| Python | 安装器创建 Python 3.12.16 私有环境，无需预装 |

不支持 Windows、macOS、ARM64 或免 Conda 的单文件可执行程序。

---

## 4. 下载与安装

### 4.1 校验发布包

```bash
ASSET=deepogt-v1.0.0.tar.gz
sha256sum -c "$ASSET.sha256"
gpg --show-keys --fingerprint RELEASE_KEY.asc
gpg --import RELEASE_KEY.asc
gpg --verify "$ASSET.sha256.asc" "$ASSET.sha256"
```

先将完整指纹与发布方通过可信渠道提供的指纹核对，再确认签名和 SHA-256 均通过后继续安装。

### 4.2 CPU 安装

```bash
tar -xzf "$ASSET"
cd deepogt-v1.0.0
./install.sh --no-register
./bin/deepogt info
```

### 4.3 GPU 安装

```bash
./install.sh --gpu --no-register
CUDA_VISIBLE_DEVICES=0 ./bin/deepogt info --gpu
```

共享服务器请把 `0` 替换为空闲 GPU 编号。

### 4.4 注册命令

```bash
./install.sh --register-only
deepogt info
```

注销：

```bash
./install.sh --unregister
```

非交互安装默认不注册；注册会修改 `~/.local/bin` 和 shell 启动文件，并保留备份。

### 4.5 只校验、不安装

```bash
./install.sh --verify-only
```

该命令验证发布包中的资源和代码清单，不创建环境、不修改 shell。

---

## 5. 快速开始

### 5.1 交互式向导

```bash
./bin/deepogt
```

### 5.2 单基因组

```bash
./bin/deepogt predict -i genome.fasta -o result.csv
```

### 5.3 目录批处理

```bash
./bin/deepogt predict -i assemblies/ -o results.csv --threads 16
```

### 5.4 严格模式与运行报告

```bash
./bin/deepogt predict --cpu --strict \
  -i assemblies/ -o predictions.csv --run-report run.json
```

### 5.5 NCBI Datasets 目录

```bash
./bin/deepogt predict -i ncbi_dataset/data/ -o results.csv \
  --recursive --id-from accession --strict --run-report run.json
```

软件会自动排除 `*_cds_from_genomic.fna`、`*_rna.fna`、`*_protein.faa` 及其 `.gz` 版本，只保留基因组组装 FASTA。

---

## 6. 输入要求

支持：

- `.fna`、`.fa`、`.fasta`、`.fas`
- 对应 `.gz` 压缩文件

FASTA 要求：

- 标题行以 `>` 开头，标题不能为空。
- 允许 IUPAC DNA 字符：`A/C/G/T/R/Y/S/W/K/M/B/D/H/V/N`。
- 每个组装至少 1,000 个明确 A/C/G/T 碱基。
- 至少包含 3 种碱基。
- 单一碱基不得超过明确碱基的 95%。
- 预测蛋白数少于 100 时默认拒绝，需显式 `--allow-low-quality`。
- gzip 按文件内容识别，不依赖 `.gz` 后缀。

---

## 7. 输出

### 7.1 CSV

当前 CLI 输出六列，UTF-8、CRLF、温度保留 4 位小数：

```csv
assembly,ogt,n_contigs,total_bp,n_proteins,warnings
GCF_014646555.1,87.2291,26,2424395,2669,
GCF_018860385.1,24.2559,22,3421657,3173,
GCF_945882885.1,20.4650,121,2675276,2668,
```

| 列 | 含义 |
| --- | --- |
| `assembly` | 样本 ID |
| `ogt` | 预测最适生长温度，°C |
| `n_contigs` | contig 数 |
| `total_bp` | 组装总碱基数 |
| `n_proteins` | 预测蛋白数 |
| `warnings` | 质量警告，多条以分号连接 |

CSV 按 `assembly` 排序并原子写入。整批失败或严格模式失败时不覆盖旧 CSV。

### 7.2 JSON 运行报告

`--run-report run.json` 记录：

- 软件版本、预测器、线程数、批大小、严格模式、递归和 ID 策略。
- 模型、代码和资源 SHA-256。
- 平台、Python 版本、开始/结束时间和耗时。
- 每个输入的路径、SHA-256、质量字段、预测值和错误。
- 输出 CSV 的 SHA-256。

---

## 8. 命令行参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `-i, --input` | 必填 | FASTA 文件或目录 |
| `-o, --output` | `ogt_predictions.csv` | 输出 CSV |
| `--threads N` | 8 | CPU 线程数，1–40；同时限制 LightGBM |
| `--cpu` / `--gpu` | auto | 互斥；auto 在 CUDA 可用时选择 GPU |
| `--batch-size N` | 4 | ESM 批大小 |
| `-q, --quiet` | 关闭 | 隐藏进度，保留警告/错误 |
| `--strict` | 关闭 | 任一失败则不写结果 |
| `--run-report JSON` | 无 | 保存运行报告 |
| `--recursive` | 关闭 | 递归扫描子目录 |
| `--id-from filename\|accession` | `filename` | 样本 ID 策略 |
| `--resume` | 关闭 | 跳过未变化的成功输入，必须与 `--run-report` 同用 |
| `--allow-low-quality` | 关闭 | 允许少于 100 个预测蛋白 |
| `--verify-resources` | 关闭 | 强制完整重算资源 SHA-256 |
| `--version` | — | 输出版本号 |

`--resume` 只在软件版本、模型资源哈希、输入 SHA-256 和预测器全部一致时复用结果；升级后会自动重算。

---

## 9. GPU 使用

```bash
CUDA_VISIBLE_DEVICES=0 ./bin/deepogt predict --gpu --strict \
  -i assemblies/ -o results.csv
```

注意：

- 默认 GPU 0；共享服务器显式设置 `CUDA_VISIBLE_DEVICES`。
- 显存不足时先检查其他任务占用，再尝试减小 `--batch-size`。
- CPU 与 GPU 预测值不同；比较结果时必须固定预测器。
- GPU 模式加载 ESM-2 650M，建议 ≥12 GB 显存。

---

## 10. 常见问题

**找不到 `conda`/`mamba`**  
安装 [Miniforge](https://github.com/conda-forge/miniforge)，确认在 `PATH` 中后重跑 `./install.sh`。

**安装后找不到 `deepogt`**  
使用 `--no-register` 时直接运行 `./bin/deepogt`；或运行 `./install.sh --register-only` 后重开终端。

**提示 `gene prediction failed`**  
检查 FASTA 标题、序列和 IUPAC 字符；合法 IUPAC 序列仍可能没有有效 ORF。

**只得到部分结果**  
默认保留成功行，失败原因写入 stderr 和 `--run-report`。需要整批失败时不写结果，使用 `--strict`。

**GPU 显存不足**  
运行 `nvidia-smi` 查看空闲卡和占用；设置 `CUDA_VISIBLE_DEVICES`；减小 `--batch-size`。

**移动安装目录后无法启动**  
整体移动目录；若环境无法启动，删除 `env/` 后重新运行 `./install.sh`。

**预测需要联网吗**  
安装阶段需要包源或缓存；安装完成后模型、代码和 ESM 权重均在本地，预测离线运行。

**为什么没有参考数据库**  
V1 模型已移除参考注释特征，因此不再需要 DIAMOND 参考库；Barrnap 仍依赖 DIAMOND 可执行文件，但发布包不包含任何参考数据库，也避免未清关参考数据的再分发问题。

---

## 11. 已知限制

| 限制 | 说明 |
| --- | --- |
| 仅 Linux x86_64 | 不支持 Windows/macOS/ARM |
| 单点预测 | 无置信区间、概率分布或弃答机制 |
| 嗜冷/超嗜热误差大 | 分别约 11.4/8.9 °C（CPU，属级测试） |
| 门级留出下降 | phylum_holdout RMSE 约 5.0 °C（CPU） |
| 单 GPU | 不支持多卡并行 |
| 逐组装处理 | 大批量队列需手工分片 |
| 训练数据不随包 | 只发布模型和训练脚本，不发布原始 OGT 标签 |
| 包体较大 | 含 ESM-2 650M 权重，下载约 1.5 GB |
| 无 GUI/服务 | 仅命令行和交互向导 |

---

## 12. 验证与复现

```bash
# 仅校验发布包
./install.sh --verify-only

# 默认回归 + CPU E2E
DEEPOGT_E2E=1 bash tests/run_all.sh

# GPU E2E
CUDA_VISIBLE_DEVICES=1 DEEPOGT_E2E=1 DEEPOGT_E2E_GPU=1 \
  ./env/bin/python tests/test_pipeline.py PipelineTests.test_gpu_compressed_input -v
```

训练脚本：

```bash
./env/bin/python training/train_v1.py \
  --workdir /path/to/project \
  --output-dir resources \
  --metrics training/v1_metrics.json \
  --threads 32
```

指标由 `training/v1_metrics.json` 记录，包含五套冻结划分、温度类别切点、嗜冷/超嗜热子集和 bootstrap 95% CI。

---

## 13. 许可、引用与数据

DeepOGT 软件本体采用 MIT 许可证。第三方依赖和 ESM-2 权重适用各自条款；详见 `THIRD_PARTY_NOTICES.md`。

V1 发布包**不包含**旧版参考蛋白库、参考注释标签、评估标签或原始 OGT 训练数据。模型训练使用项目内部冻结数据，原始标签不随包分发。

引用软件时记录：

- `DeepOGT v1.0.0`
- 下载包 SHA-256
- CPU/GPU 预测器
- 关键依赖版本

GPU 结果还应引用 ESM-2 原论文：

> Lin et al., *Evolutionary-scale prediction of atomic-level protein structure with a language model*, Science (2023), DOI: 10.1126/science.ade2574.

---

## 14. 发布信息

- 版本：`v1.0.0`
- 发布日期：2026-12-02
- 支持平台：Linux x86_64
- 发布资产：源码/资源包、`.sha256`、`.sha256.asc`、`RELEASE_KEY.asc`、`RELEASE_KEY_ID`
- 包内校验：`resources/SHA256SUMS`、`resources/CODE_SHA256SUMS`
- 运行自检：`./bin/deepogt info`、`./install.sh --verify-only`
