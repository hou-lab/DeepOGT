# DeepOGT v1.0.0 文档与文件说明

本文件说明发布包中每类文件的作用、读者和维护规则。

## 1. 先读哪一份

| 目的 | 文档 |
| --- | --- |
| 第一次安装和使用 | `RELEASE_README.zh-CN.md` / `README.md` |
| 开发者交付、验收、架构 | `DELIVERY.md` |
| 模型训练与数据来源 | `PROVENANCE.md`、`training/v1_metrics.json` |
| 许可与第三方依赖 | `LICENSE`、`THIRD_PARTY_NOTICES.md` |
| 引用 | `CITATION.cff`、`CITATION.md` |
| 文件能否修改/删除 | 本文件 |

## 2. 顶层文件

| 文件 | 作用 |
| --- | --- |
| `README.md` | 英文用户手册 |
| `README.zh-CN.md` | 中文用户手册 |
| `RELEASE_README.zh-CN.md` | GitHub Release 发布说明 |
| `DELIVERY.md` | 开发者交付文档：架构、环境、测试、验收、风险 |
| `PROVENANCE.md` | 模型、训练数据与资源来源 |
| `DOCUMENTS.md` | 本文件 |
| `THIRD_PARTY_NOTICES.md` | 第三方依赖和模型许可 |
| `CITATION.cff` / `CITATION.md` | 引用元数据 |
| `OPTIMIZATION.md` | V1 整改与验证记录 |
| `LICENSE` | MIT 软件许可证 |
| `install.sh` | CPU/GPU 安装、注册、注销、只校验模式 |
| `bin/deepogt` | 启动器，由安装器生成或随包提供 |
| `environment.yml` | 直接依赖清单 |
| `conda-linux-64.lock` | CPU 环境显式锁 |
| `requirements-gpu.lock` | GPU wheel 哈希锁 |

## 3. 运行时代码

| 文件 | 作用 |
| --- | --- |
| `deepogt/__init__.py` | 版本号 `v1.0.0` |
| `deepogt/__main__.py` | `python -m deepogt` 入口 |
| `deepogt/cli.py` | CLI、输入收集、预检、CSV/JSON 输出、向导 |
| `deepogt/fasta.py` | FASTA 结构、IUPAC、复杂度、最小长度、SHA-256 |
| `deepogt/embedding.py` | ESM-2 加载、窗口切分、池化、投影、量化 |
| `deepogt/_annotate.py` | Prodigal、Barrnap、tRNAscan-SE 调用与超时 |
| `deepogt/_core.py` | 蛋白组、基因组 k-mer、RNA、特征向量 |
| `deepogt/_model.py` | 开放 JSON 模型加载、LightGBM 打分 |
| `deepogt/_pipeline.py` | 单组装编排、输入准备、批处理、CSV |

V1 不再包含 `.so`、`_crypto.py`、DIAMOND 参考库或参考注释标签。运行时全部为可读 Python。

## 4. 模型与资源

| 文件 | 作用 |
| --- | --- |
| `resources/model_cpu.json.gz` | CPU 模型，35 个无参考特征 |
| `resources/model_gpu.json.gz` | GPU 模型，12 个无参考特征 + 512 维 PLM + ridge |
| `resources/plm_encoder.npz` | ESM-2 投影/量化参数 |
| `resources/SHA256SUMS` | 模型、ESM 和投影资源哈希 |
| `resources/CODE_SHA256SUMS` | 运行代码、安装器、锁文件哈希 |
| `models/esm2_t33_650M_UR50D/` | ESM-2 650M 权重与模型卡 |

模型 JSON 包含 `schema=4`、`features`、`descriptors`、LightGBM 模型字符串、可选 ridge 和训练元信息。

## 5. 训练与测试

| 文件 | 作用 |
| --- | --- |
| `training/train_v1.py` | 重训、五套划分评估、bootstrap CI、导出资源 |
| `training/feature_layout.json` | 冻结特征顺序，明确 63/40 特征中哪些保留 |
| `training/v1_metrics.json` | 五套划分、分层指标、切点、置信区间 |
| `tests/run_all.sh` | 默认运行冒烟、单元和 CPU E2E |
| `tests/test_pipeline.py` | CPU/GPU 三例金标准与无效输入 |
| `tests/test_v1_fixes.py` | V1 修复回归 |
| `tests/test_release_contract.py` | 版本、资产、包清单和 README 一致性 |
| `tests/test_install.py` | 安装器、启动器、只校验、注销 |
| `tests/test_training.py` | 特征 descriptor 映射 |

测试命令：

```bash
DEEPOGT_E2E=1 bash tests/run_all.sh
CUDA_VISIBLE_DEVICES=1 DEEPOGT_E2E=1 DEEPOGT_E2E_GPU=1 \
  ./env/bin/python tests/test_pipeline.py PipelineTests.test_gpu_compressed_input -v
```

## 6. 发布工具

| 文件 | 作用 |
| --- | --- |
| `tools/build_release.py` | 白名单打包、清单校验、2 GiB 限制检查 |
| `tools/sign_release.sh` | 对 `.sha256` 做 GPG 分离签名并导出公钥 |
| `tools/README.md` | 发布操作说明 |

## 7. 不进入发布包的内容

以下目录仅用于本机回滚和审计，**不得上传或分发**：

- `legacy_binaries/`：旧 `.so`。
- `legacy_unlicensed/`：旧参考库、参考标签、密封模型包。
- `env/`：本机 Conda 环境。
- `.git/`：版本库。
- `dist/`：构建产物，仅上传生成的资产。

## 8. 维护规则

1. 修改 CLI 行为后同步更新 README、`DELIVERY.md` 和测试。
2. 修改模型后重新生成 `resources/SHA256SUMS`、`CODE_SHA256SUMS` 和 `training/v1_metrics.json`。
3. 不要重新引入 `db/ref.dmnd`、`reference_labels.pkg` 或 `.so`。
4. 发布前运行 `python3 tools/build_release.py --check`。
5. 发布包必须同时提供 `.sha256`、`.sha256.asc` 和 `RELEASE_KEY.asc`。
