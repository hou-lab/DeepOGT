# DeepOGT v1.0.0 开发者交付文档

| 项目 | 内容 |
| --- | --- |
| 交付版本 | `v1.0.0`，首个正式 V1 版本 |
| 交付日期 | 2026-12-02 |
| 支持平台 | Linux x86_64 |
| 交付形态 | 源码/资源 tar.gz + SHA-256 + GPG 签名 + 公钥 |
| 发布状态 | V1 正式交付版；最终门禁记录见第 9 节 |
| 文档读者 | 开发者、测试、部署管理员、发布负责人 |

---

## 1. 交付摘要

DeepOGT v1.0.0 从原核生物基因组 FASTA 预测连续 OGT。V1 的核心变化是**移除旧版参考蛋白库和参考注释标签**，模型只使用可从输入基因组直接计算的特征，因此发布包不再包含许可未清关的参考数据。

已完成的整改：

- 移除 `db/ref.dmnd`、`reference_labels.pkg`、密封模型包和 5 个 `.so`。
- 公开 `_annotate.py`、`_core.py`、`_model.py`、`_pipeline.py` 及训练脚本。
- 模型改为 gzip JSON 开放格式，去掉自定义加密/密钥。
- 修复 sidecar 误收、gzip 魔数/后缀不一致、resume 跨版本复用。
- 安装器新增 `--verify-only`，允许无预生成 `bin/deepogt` 的源码包安装。
- GPU 自检增加投影和打分；`--threads` 传递到 LightGBM。
- 默认测试运行 CPU E2E，不再把真实管线测试静默跳过。
- 增加包白名单、清单校验、2 GiB 限制检查和 GPG 签名工具。

---

## 2. 架构

### 2.1 入口与数据流

```text
bin/deepogt
  -> env/bin/python -B -sP -m deepogt
  -> deepogt.cli.main()
  -> predict / info / wizard

FASTA / 目录
  -> cli._collect_assemblies()
  -> fasta.inspect_assembly()
  -> _pipeline.predict_many()
       -> _prepare_input()
       -> _annotate.call_genes()
            Prodigal / Barrnap / tRNAscan-SE
       -> _core.build_vector()
            protein composition / k-mer / rRNA / tRNA
       -> _model.Predictor.score()
            CPU: LightGBM 35 descriptors
            GPU: 12 descriptors + 512-d PLM + ridge -> LightGBM
  -> CSV + JSON report
```

### 2.2 模块

| 模块 | 职责 |
| --- | --- |
| `cli.py` | 参数、输入收集、预检、批处理、CSV/JSON、向导 |
| `fasta.py` | 流式 FASTA/IUPAC/复杂度/长度校验和 SHA-256 |
| `_annotate.py` | 三个外部工具的调用、日志、超时和错误翻译 |
| `_core.py` | 蛋白组、k-mer、RNA、特征向量 |
| `_model.py` | 开放 JSON 模型加载、宽度校验、LightGBM 打分 |
| `_pipeline.py` | 输入准备、单组装编排、临时目录、批处理、CSV |
| `embedding.py` | ESM-2 加载、窗口、池化、投影、量化 |
| `training/train_v1.py` | 重训、五套划分评估、bootstrap CI、导出资源 |

### 2.3 模型

| 项目 | CPU | GPU |
| --- | --- | --- |
| 特征数 | 35 | 12 + 512 PLM + 1 ridge |
| 参考注释特征 | 无 | 无 |
| 模型 | LightGBM 600 树 | LightGBM + ridge 校准 |
| 资源 | `model_cpu.json.gz` | `model_gpu.json.gz` + `plm_encoder.npz` |
| 训练划分 | genus_holdout train（10,204） | 同左 |
| 测试划分 | genus_holdout test（2,548） | 同左 |

---

## 3. 依赖与环境

### 3.1 系统

| 项目 | 要求 |
| --- | --- |
| OS | Linux x86_64 |
| 内存 | 2 GB/worker 最低，4 GB 建议 |
| 磁盘 | CPU 15 GB；GPU 25 GB |
| GPU | NVIDIA，建议 12 GB 显存，CUDA 12.4 兼容驱动 |
| 安装 | Miniforge/Conda、Bash、sha256sum、tar、gzip、gpg |

### 3.2 运行时

- Python 3.12.16（安装器私有环境）
- NumPy 2.5.5
- LightGBM 4.7.0
- pandas 3.1.1、scikit-learn 1.9.1、joblib 1.6.0（训练/辅助）
- Prodigal 2.6.3、Barrnap 1.10.x、tRNAscan-SE 2.0.13
- GPU：PyTorch 2.6.0+cu124、Transformers 5.24.1、Tokenizers 0.23.3

V1 不再需要 DIAMOND 参考库或参考数据库；Barrnap 仍依赖 DIAMOND 可执行文件，由锁文件安装。

### 3.3 环境变量

| 变量 | 作用 |
| --- | --- |
| `DEEPOGT_HOME` | 资源根目录，启动器自动设置 |
| `DEEPOGT_QUIET=1` | 隐藏进度 |
| `DEEPOGT_DEBUG=1` | 输出异常堆栈 |
| `XDG_CACHE_HOME` | 资源摘要缓存 |
| `TMPDIR` | 临时工作目录 |
| `CUDA_VISIBLE_DEVICES` | 选择 GPU，启动器默认 0 |
| `OMP_NUM_THREADS` 等 | 由启动器按 `--threads` 设置 |

---

## 4. 安装与运行

### 4.1 全新安装

验签前通过发布方的可信渠道确认公钥的完整指纹。

```bash
sha256sum -c deepogt-v1.0.0.tar.gz.sha256
gpg --show-keys --fingerprint RELEASE_KEY.asc
gpg --import RELEASE_KEY.asc
gpg --verify deepogt-v1.0.0.tar.gz.sha256.asc deepogt-v1.0.0.tar.gz.sha256
tar -xzf deepogt-v1.0.0.tar.gz
cd deepogt-v1.0.0
./install.sh --no-register
./bin/deepogt info
```

GPU：

```bash
./install.sh --gpu --no-register
CUDA_VISIBLE_DEVICES=0 ./bin/deepogt info --gpu
```

只校验：

```bash
./install.sh --verify-only
```

### 4.2 运行

```bash
./bin/deepogt
./bin/deepogt predict -i genome.fasta -o result.csv
./bin/deepogt predict -i assemblies/ -o results.csv --threads 16
./bin/deepogt predict -i ncbi_dataset/data/ -o results.csv \
  --recursive --id-from accession --strict --run-report run.json
```

### 4.3 输出

CSV 六列：

```csv
assembly,ogt,n_contigs,total_bp,n_proteins,warnings
GCF_014646555.1,87.2291,26,2424395,2669,
```

JSON 报告 schema 2，记录软件/资源哈希、输入哈希、质量字段、错误、耗时和输出摘要。

### 4.4 退出码

| 码 | 含义 |
| ---: | --- |
| 0 | 结果已写入或 info 就绪 |
| 1 | 运行错误、全部失败或 strict 失败 |
| 2 | 输入/参数错误 |
| 130 | 用户取消 |

---

## 5. 配置

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--threads` | 8 | 1–40，同时限制 BLAS/OpenMP 和 LightGBM |
| `--cpu` / `--gpu` | auto | 互斥 |
| `--batch-size` | 4 | ESM 批大小 |
| `--strict` | off | 任一失败不写 CSV |
| `--run-report` | 无 | JSON 运行报告 |
| `--recursive` | off | 递归扫描 |
| `--id-from` | filename | filename/accession |
| `--resume` | off | 需 `--run-report`；版本/资源/输入任一变化则重算 |
| `--allow-low-quality` | off | 允许 <100 蛋白 |
| `--verify-resources` | off | 强制完整哈希 |

没有独立配置文件。

---

## 6. 测试与验收

### 6.1 测试命令

```bash
# 默认运行冒烟 + 单元 + CPU E2E
DEEPOGT_E2E=1 bash tests/run_all.sh

# GPU E2E
CUDA_VISIBLE_DEVICES=1 DEEPOGT_E2E=1 DEEPOGT_E2E_GPU=1 \
  ./env/bin/python tests/test_pipeline.py PipelineTests.test_gpu_compressed_input -v

# 包契约
python3 tools/build_release.py --check
```

### 6.2 覆盖范围

- FASTA/IUPAC/gzip/低复杂度/短输入。
- sidecar 排除、递归/非递归一致。
- 重复 ID、部分失败、strict、原子写入、报告失败保留 CSV。
- resume 版本/资源/质量/预测器校验。
- 安装器：语法、启动器、注销、只校验、缺失 launcher。
- 真实 CPU/GPU 三例金标准。
- 包版本、资产、清单、README 一致性。
- 训练 descriptor 映射。

### 6.3 验收标准

- [x] 发布包不含未清关参考数据和 `.so`。
- [x] `resources/SHA256SUMS`、`CODE_SHA256SUMS` 全部通过。
- [x] CPU/GPU 干净安装和 `info` 通过。
- [x] CPU E2E 通过。
- [x] GPU E2E 通过。
- [x] 发布包小于 GitHub 2 GiB 单资产限制。
- [x] `.sha256` 与 GPG 分离签名生成。
- [x] 版本、README、CITATION、测试一致。
- [x] 训练指标和五套划分记录在 `training/v1_metrics.json`。

---

## 7. 精度与结论边界

属级留出（主报告）：

| 预测器 | RMSE | MAE | R² | 95% CI |
| --- | ---: | ---: | ---: | ---: |
| CPU | 4.067 | 2.721 | 0.809 | 3.872–4.254 |
| GPU | 3.357 | 2.300 | 0.870 | 3.193–3.513 |

五套划分和分层结果见 `training/v1_metrics.json`。温度切点：≤15、15–45、45–80、≥80 °C。

结论边界：

- 预测有效性、统计关联和机制解释是三个层级；本软件只提供预测值，不提供因果解释。
- 嗜冷/超嗜热子集样本少、误差大，必须单列报告。
- 门级留出性能明显下降，跨远缘谱系使用需谨慎。
- 输出是单点估计，不含不确定性量化。

---

## 8. 发布包与分发

### 8.1 资产

- `deepogt-v1.0.0.tar.gz`
- `deepogt-v1.0.0.tar.gz.sha256`
- `deepogt-v1.0.0.tar.gz.sha256.asc`
- `RELEASE_KEY.asc`
- `RELEASE_KEY_ID`

### 8.2 GitHub 限制

GitHub Release 单个资产必须小于 2 GiB，每个 Release 最多 1,000 个资产；总大小和带宽不限制。构建脚本会在压缩后检查 2 GiB 限制。

### 8.3 白名单

发布包只包含 `tools/build_release.py` 中 `REQUIRED` 和受控资源目录；显式排除：

- `legacy_binaries/`
- `legacy_unlicensed/`
- `env/`
- `.git/`
- `dist/`
- 缓存、临时文件和旧压缩包

### 8.4 签名

```bash
python3 tools/build_release.py
bash tools/sign_release.sh
```

签名器使用 `RELEASE_KEY_ID` 中的完整指纹，并用项目公钥复验新签名。私钥和口令保存在项目外的专用签名目录中。签名、公钥和指纹文件输出到校验文件所在目录。密钥轮换后，通过发布方的可信渠道同步新指纹。签名目录的配置见 [发布工具说明](tools/README.md)。

---

## 9. 最终验收记录

| 检查 | 结果 |
| --- | --- |
| 非 E2E 测试 | 70 个通过（含 smoke、安装、回归、发布契约、训练 helper） |
| CPU E2E | 2 个通过，官方三例输出 87.2291 / 24.2559 / 20.4650 °C |
| GPU E2E | 1 个通过，示例输出 83.7662 °C |
| 资源/代码清单 | 全部 OK |
| 干净安装 | 最终包解压后 `install.sh --no-register` 通过 |
| 干净安装预测 | `GCF_014646555.1` 输出 87.2291 °C，六列 CSV，运行报告 `failed=0` |
| 包契约 | `build_release.py --check` 通过 |
| 签名 | `.sha256` 的 GPG 分离签名验证通过 |

验收命令：

```bash
DEEPOGT_E2E=1 bash tests/run_all.sh
CUDA_VISIBLE_DEVICES=1 DEEPOGT_E2E=1 DEEPOGT_E2E_GPU=1 \
  ./env/bin/python tests/test_pipeline.py PipelineTests.test_gpu_compressed_input -v
python3 tools/build_release.py --check
```

---

## 10. 残留限制

- 仅 Linux x86_64。
- 单点预测，无置信区间/弃答。
- 嗜冷、超嗜热和门级留出误差较大。
- 单 GPU、逐组装处理。
- 原始 OGT 训练标签不随包发布；训练复现需要项目内部数据。
- 包体含 ESM-2 650M，约 1.5 GB 下载。
- 无 GUI/REST 服务。
