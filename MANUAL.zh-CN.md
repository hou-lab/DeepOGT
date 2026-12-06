# DeepOGT v1.0.0 软件使用、实现与维护手册

适用于 DeepOGT v1.0.0 正式签名交付件和同版本源码。面向三类读者。使用者从第 1、2、6、10 节开始，开发者从第 3、4、5、7、8 节开始，维护者查第 8–11 节。

本手册对应的发布归档为 `deepogt-v1.0.0.tar.gz`。归档 SHA-256 为 `df0e9442e40c991dafadf145c8858ea32fdc30c021e3a4700176a1b8261ced12`，发布公钥完整指纹为 `27FF4670930073E8E390E9993AAD26C143C0A674`。部署前通过发布方的可信渠道确认指纹。随包的 [用户说明](RELEASE_README.zh-CN.md)、[交付说明](DELIVERY.md) 和 [模型来源](PROVENANCE.md) 可交叉查阅。实现细节以下文链接的源码为准。

## 1. 软件解决什么问题

DeepOGT 接收**原核生物基因组组装**的核酸 FASTA，自动进行基因与 RNA 注释，提取模型所需特征，然后为每个通过检查的组装输出一个以摄氏度计的最佳生长温度（OGT）预测值。一个 FASTA 文件对应一个组装，文件内可以有多条 contig。批处理输出按组装标识组织，结果以 CSV 交付，运行报告可选 JSON。

| 工况 | 使用方式 | 依赖与计算 |
| --- | --- | --- |
| CPU 预测 | `predict --cpu` | Prodigal、Barrnap、tRNAscan-SE、DIAMOND 可执行文件及 Python 数值环境。LightGBM 用 35 项描述符打分。 |
| GPU 预测 | `predict --gpu` | 共用 CPU 注释步骤。新增本地 ESM-2、PyTorch/CUDA 与 Transformers，生成蛋白语言模型特征，再由 LightGBM 打分。 |
| 自动选择 | 省略 `--cpu` 和 `--gpu` | 正常完整安装中，GPU 模型文件存在且 CUDA 可用时选 GPU，否则选 CPU。明确指定 GPU 时，CUDA 不可用会报错。 |
| 开发和重训 | `training/train_v1.py` | 读取项目内部冻结标签、特征矩阵、PLM 矩阵和划分文件。日常 FASTA 推理直接使用发布权重。 |

当前支持 Linux x86_64。建议每个并发作业预留 4 GB 内存，CPU 安装约 15 GB 存储，GPU 安装约 25 GB 和一张 CUDA 12.4 兼容的 NVIDIA 卡，建议 12 GB 以上显存。具体资源消耗随组装大小、蛋白数和批大小而变。已安装的启动器使用本地模型与本地工具，预测可离线运行。Barrnap 依赖 DIAMOND **程序**，发布版模型没有旧参考蛋白库依赖。参见 [系统要求](README.zh-CN.md) 和 [锁文件](conda-linux-64.lock)。

## 2. 安装、首次运行和日常命令

将发布归档、`.sha256`、`.sha256.asc` 和 `RELEASE_KEY.asc` 放在同一目录。先用 `gpg --show-keys --fingerprint RELEASE_KEY.asc` 显示公钥指纹，与发布方给出的完整指纹核对。`RELEASE_KEY_ID` 是便于核对的文本副本。下面的命令使用独立密钥环验签，核对签名者指纹并校验归档，然后才解包。

```bash
(
  set -euo pipefail
  ASSET=deepogt-v1.0.0.tar.gz
  EXPECTED_FINGERPRINT=27FF4670930073E8E390E9993AAD26C143C0A674
  verify_home="$(mktemp -d)"
  trap 'rm -rf -- "$verify_home"' EXIT
  gpg --batch --homedir "$verify_home" --import RELEASE_KEY.asc
  status="$(gpg --batch --homedir "$verify_home" --status-fd 1 \
    --verify "$ASSET.sha256.asc" "$ASSET.sha256")"
  printf '%s\n' "$status" | awk -v fp="$EXPECTED_FINGERPRINT" \
    '$2 == "VALIDSIG" && $3 == fp { valid = 1 } END { exit !valid }'
  sha256sum --strict -c "$ASSET.sha256"
  tar -xzf "$ASSET"
)
```

验签和解包成功后，在同一目录执行安装命令。

```bash
cd deepogt-v1.0.0
./install.sh --verify-only
./install.sh --no-register
./bin/deepogt info --json
```

使用 GPU 时，在解压后的项目根目录执行 `./install.sh --gpu --no-register`。已成功安装 CPU 环境且要沿用它时可加 `--reuse`。安装器会执行 GPU 自检，共享机器从安装开始就要选定可用设备，例如 `CUDA_VISIBLE_DEVICES=1 ./install.sh --gpu --no-register`。自检和预测也使用相同的设备选择，例如 `CUDA_VISIBLE_DEVICES=1 ./bin/deepogt info --gpu --json`。启动器在变量为空或未设置时使用 GPU 0。

```bash
# 单个官方样例，显式使用 CPU
./bin/deepogt predict --cpu --strict \
  -i examples/genomes/GCF_014646555.1.fasta \
  -o results.csv --run-report run.json

# 上一次示例成功后，在同一运行目录复用结果
./bin/deepogt predict --cpu --strict --resume \
  -i examples/genomes/GCF_014646555.1.fasta \
  -o results.csv --run-report run.json

# NCBI Datasets 等目录树的批处理
./bin/deepogt predict --cpu --strict --recursive --id-from accession \
  -i ncbi_dataset/data -o batch.csv --run-report batch.json --threads 8

# GPU 批处理，按可用显存设置蛋白窗口批大小
CUDA_VISIBLE_DEVICES=1 ./bin/deepogt predict --gpu --batch-size 4 \
  -i assemblies -o gpu.csv --run-report gpu.json
```

| 命令或选项 | 行为 |
| --- | --- |
| `./bin/deepogt` | 有交互终端时打开向导，询问输入、输出和线程，CUDA 可用时还会询问是否用 GPU。无交互终端时显示帮助并返回 2。 |
| `deepogt --version`、`predict --help` | 查看版本和实际参数。 |
| `info [--gpu] [--json]` | 检查外部程序、代码、资源和模型加载。GPU 自检再执行一条短蛋白的 ESM 推理、512 维投影和打分。官方样例负责验证真实注释链。 |
| `-i/--input`、`-o/--output` | 输入文件或目录。输出默认当前目录下的 `ogt_predictions.csv`。 |
| `--threads N` | 默认 8，限制在 1–40。这是单次运行的线程配置，会用于 LightGBM 和数值库。Barrnap 在当前注释实现中显式使用 1 线程。 |
| `--batch-size N` | GPU 每批蛋白窗口数，默认 4，最小 1。组装在管线中逐个执行。 |
| `--recursive`、`--id-from accession` | 默认只扫顶层。在 accession 模式下尝试从文件名提取带版本号的 GCF、GCA 或 GCM 标识，找不到时回退到文件名形式。 |
| `--strict`、`--run-report FILE` | 严格模式下，任一样本失败都会阻止 CSV 替换。JSON 报告仍可记录每个样本状态。 |
| `--resume` | 必须与 `--run-report` 一起用。检查旧报告、旧 CSV、输入及模型签名后复用成功行，详见第 6 节。 |
| `--allow-low-quality` | 放宽少于 100 条预测蛋白的结果门槛。FASTA 预检与有限特征要求仍适用。 |
| `--verify-resources`、`-q/--quiet` | 前者要求校验路径绕过持久化资源摘要缓存。后者隐藏进度和完成提示，保留错误及警告。 |

使用 `./install.sh --register-only` 可为已有安装注册全局命令。注册涉及 `~/.local/bin/deepogt` 与 shell 启动文件。多版本并存或共享账号下，用各安装目录的 `./bin/deepogt` 可以明确选择版本。`--unregister` 处理命令和 shell 注册，私有 `env/` 的清理由操作者管理。参见 [安装器](install.sh) 和 [参数正文](deepogt/cli.py)。

## 3. 端到端的调用链

```mermaid
flowchart TD
    A["bin/deepogt 设置环境"] --> B["env/bin/python -m deepogt"]
    B --> C["__main__.py → cli.main"]
    C --> I["info 工具与模型自检"]
    C --> P["predict 收集输入、解析模式、预检"]
    P --> F["fasta.inspect_assembly 校验并记录输入哈希"]
    F --> R{"符合续跑条件？"}
    R -->|是| U["复用旧成功记录"]
    R -->|否| T["_pipeline.predict_assembly 建立临时工作区"]
    T --> N["_annotate.call_genes 注释与组装统计"]
    N --> K["_core.build_vector 按模型顺序计算描述符"]
    K --> M["_model.Predictor.score"]
    N -->|仅 GPU 分支| E["embedding.EsmEmbedder / Projector"]
    E --> M
    M --> S["CLI 关联样本 ID、质量判定和汇总"]
    U --> S
    S --> O["CSV 与可选 JSON 运行报告"]
```

1. **安装及启动。** `install.sh` 先检查资源与代码清单，再根据 `conda-linux-64.lock` 创建或更新项目内 `env/`。`--gpu` 额外执行 pip 的哈希锁定安装和 `pip check`。安装器修整环境脚本解释器路径、生成启动器并运行自检。`bin/deepogt` 从真实脚本位置确定项目根，设置 `DEEPOGT_HOME`、`PATH`、`PYTHONPATH`、CUDA 可见设备、离线和线程环境，然后通过 `env/bin/python -B -sP -m deepogt` 进入 Python。[安装器](install.sh) · [启动器](bin/deepogt)
2. **输入收集与全局预检。** `cli._predict` 调用 `_pipeline.collect_assemblies`。直接传文件时，后缀由实际 FASTA 校验兜底。扫目录时按 `.fa/.fna/.fasta/.fas` 及相应 `.gz` 发现候选，排除已知 CDS、RNA 和蛋白 sidecar。CLI 先检查重复样本 ID、外部命令探测、GPU 能力、输入与输出路径冲突及可写性，再核对所选模式的运行资源。一般每次将待处理路径提交给 `predict_many`，accession 模式逐路径提交，以区分不同目录中可能相同的文件名。[CLI](deepogt/cli.py) · [管线](deepogt/_pipeline.py)
3. **FASTA 和输入哈希。** `fasta.inspect_assembly` 根据文件头的 gzip 魔数选择解压读法，逐行验证非空标题和 contig、IUPAC DNA 字符、至少 1,000 个明确 A/C/G/T 碱基、至少三种明确碱基且最大单碱基占比不超过 95%。它同时记录原文件字节的 SHA-256，gzip 文件哈希针对压缩字节。重新压缩可能触发续跑失效，即使解压内容相同。[FASTA 预检](deepogt/fasta.py)
4. **暂存与注释。** 对每个待算组装创建临时目录，普通 FASTA 链接为 `assembly.fna`，gzip 解压到该名字。先统计 N50、长度和 contig 数，然后依次调用 Prodigal、Barrnap 和 tRNAscan-SE。每次外部命令的默认超时为 3,600 秒。中间 FASTA、GFF 和日志在工作区内生成，单组装结束后由 `finally` 清理。批处理会捕获单个组装的异常并把结果返回 CLI。[注释调用](deepogt/_annotate.py) · [单组装执行](deepogt/_pipeline.py)
5. **特征与打分。** 根据所加载模型里的 `descriptors` 按顺序生成有限数值的描述符向量。GPU 模式再对蛋白组做嵌入。模型返回温度后，CLI 使用返回 ID 原值关联预测，按每条输入的质量与运行状态决定写出内容。外部呈现 ID 与内部匹配 ID 各在自己的边界生成，返回 ID 无需再剥一次后缀。[特征向量](deepogt/_core.py) · [模型](deepogt/_model.py) · [结果关联](deepogt/cli.py)

## 4. 注释文件与特征如何生成

| 步骤 | 中间产物 | 作用和关键分支 |
| --- | --- | --- |
| 统计 | 内存中的 `n_contigs`、`total_bp`、`n50`、`max_contig` | N50 是按 contig 长度从大到小累加，累计达到总长一半时对应的 contig 长度。N50 ≥ 50,000 且 contig 数 ≤ 200 时 Prodigal 选 `single`，其余选 `meta`。 |
| Prodigal | `proteins.faa`、`coding.fna`、`genes.gff` | 蛋白序列用于描述符，GPU 模式也对同一文件做 ESM。CDS 和 GFF 是注释中间产物。 |
| Barrnap | `rrna.fna`、`rrna.gff` | 识别 rRNA，通过 GFF 中的 5S、16S、23S 标签区分类型。当前调用沿用 Barrnap 默认设置，维护者评估古菌时应核对注释覆盖。 |
| tRNAscan-SE | `trna.fna`、`trna.gff`、`trna.out` | 提供 tRNA 序列及分值。当前代码根据退出码和日志尾部的错误信息判定部分失败，缺失或无记录的 RNA 分支可能产生零值。 |
| 质量告警 | `warnings` 列及运行报告 | 小于 1 Mb、contig 数大于 2,000、N50 非零且小于 5 kb、预测蛋白数少于 800 会各自触发告警。少于 100 默认由 CLI 拒绝输出。 |

`_core.Proteome` 的组成描述符使用原序列长度至少 30 的蛋白，从清洗后的标准氨基酸累计频率、相邻二肽等指标。CSV 中的 `n_proteins` 取预测蛋白文件的记录数，因此该列与描述符所用的蛋白数可以不同。RNA 描述符包括 GC、16S/23S 或 tRNA 的统计和 tRNA 平均分。`D2_rna_gc` 使用按长度排序的前 6 条 rRNA 和原顺序前 60 条 tRNA，以序列长度加权合并 GC。没有可用序列时返回 0。[特征实现](deepogt/_core.py)

`_core.Genome` 读取全部 contig，拼接并去除非 A/C/G/T 字符，统计模型所需 6-mer 及其反向互补的重叠出现次数。当前实现会让部分窗口跨 contig 或模糊碱基边界，因此比较组装的两次结果时应保留原 contig 顺序。若要改为逐 contig、逐连续 ACGT 片段计数，先比对冻结特征定义和模型输入，再评估是否重训与更新金标准。`Annotation` 是源码中的旧描述符兼容实现，当前发布模型和推理链没有传入参考注释上下文。[特征实现](deepogt/_core.py)

## 5. CPU 与 GPU 打分的完整路径

CPU 和 GPU 共享注释层。GPU 名称指它使用 GPU 完成 ESM-2 嵌入的预测路径，最后的 LightGBM 打分仍按 CPU 线程参数执行。两条路径是不同模型，同一 FASTA 的两个预测值可以不同。

| 阶段 | CPU 模型 | GPU 模型 |
| --- | --- | --- |
| 描述符 | 35 项 | 12 项 |
| 蛋白语言模型 | 无此步骤 | 本地 ESM-2 650M，蛋白原始嵌入宽度 1,280，最终蛋白组向量宽度 512 |
| LightGBM 输入 | 35 项描述符，顺序由模型定义 | `[512 维 PLM, 12 项描述符, 1 个岭回归分数]`，共 525 列 |
| 输出 | 摄氏度单点预测 | 摄氏度单点预测 |

GPU 路径中，`embedding.read_sequences` 读取并清洗蛋白。超长蛋白按最多 1,024 残基的窗口切开，重叠 128 残基。窗口按长度排序再分批，以降低批内填充开销。ESM-2 取末层隐藏状态，按氨基酸 token 掩码做平均池化。按窗口长度把结果聚合回每条蛋白，重叠部分按所在窗口参与计算。`Projector` 使用冻结参数做通道标准化、PCA 投影、量化与反量化，然后对蛋白取均值得到 512 维蛋白组向量。最终岭回归分数由冻结系数和截距计算。[嵌入实现](deepogt/embedding.py) · [模型配置](models/esm2_t33_650M_UR50D/config.json)

两个 `model_*.json.gz` 使用 schema 4。`features` 和 `descriptors` 记录列语义及顺序，`model` 保存 LightGBM 文本模型，GPU 的 `ridge` 保存 512 个系数及截距，`meta` 保存训练划分、标签哈希及温度边界。`Predictor.score` 检查输入宽度，预测后把数值截到当前两个资源记录的 4–106 °C 区间。这个区间是标签范围，也就是模型输出限幅，不能用于判断单个样本的置信程度。[资源加载与打分](deepogt/_model.py) · [模型和数据来源](PROVENANCE.md)

## 6. 结果、失败和续跑

上述 CPU 示例的输出如下，具体数值可与测试夹具及验证结果对照。

```csv
assembly,ogt,n_contigs,total_bp,n_proteins,warnings
GCF_014646555.1,87.2291,26,2424395,2669,
```

| 字段 | 含义 |
| --- | --- |
| `assembly` | 写出样本标识，默认整理自文件名。 |
| `ogt` | 摄氏度单点预测，CSV 输出保留四位小数。 |
| `n_contigs`、`total_bp` | contig 数与组装总碱基数。 |
| `n_proteins` | Prodigal 输出的蛋白记录数。 |
| `warnings` | 质量告警，多个告警合并为一个文本字段。 |

CSV 为 UTF-8、CRLF，按样本标识排序。以 `=`、`+`、`-`、`@` 开头的文本字段会加前导单引号以减少电子表格误解析。CLI 先在目标父目录内写临时文件，再原子替换最终 CSV。直接在 Python 内调用 `_pipeline.write_csv` 时，该函数写所给路径，原子替换由上层 CLI 提供。[CSV 代码](deepogt/_pipeline.py) · [提交与报告](deepogt/cli.py)

JSON 报告的 `schema_version` 为 2。顶层包括 `software_version`、`predictor`、`resource_sha256`、线程配置、时间、`succeeded`、`failed`、`output_written`、`output_sha256` 和 `assemblies`。每条 assembly 可包含输入路径、输入 SHA-256、`fasta` 预检统计、质量和温度、耗时、`resumed` 或 `error`。结果保留内部浮点精度。早期全局异常可能只留下一个较小的错误报告。CSV 与报告各自原子写入，不构成一次事务，报告写失败会输出警告并可能保留已经写好的 CSV。自动化任务应同时检查退出码、`failed`、`output_written` 和文件摘要。

| 情况 | 结果与返回码 |
| --- | --- |
| 有成功样本，普通模式 | 写成功行。如部分失败，仍可能返回 `0`，stderr 和报告记录失败项。 |
| 有失败样本，启用严格模式 | 不替换 CSV，返回 `1`，正常报告分支可记录失败和已算成功的记录。 |
| 全部样本失败或运行错误 | 通常返回 `1`，已有 CSV 保留。 |
| 参数或部分输入错误 | 返回 `2`，如缺少必填参数、重复 ID 等。单条 FASTA 内容错误通常走组装级失败分支。 |
| 交互取消 | 通常返回 `130`。 |

**续跑要求。** 旧报告需能读取，软件版本和所用代码、模型及资源摘要需匹配，旧报告指向的 CSV 需仍存在且 SHA-256 一致。普通模式下部分成功并写出 CSV 时，可以复用其中符合条件的成功行。严格模式因任一样本失败而阻止本次写出时，报告的 `output_sha256` 为 `null`，下一次需重算该批次，即使磁盘上保留更早的 CSV。单条记录还要求新旧样本 ID、输入 SHA-256 和预测模式匹配，再应用当前蛋白数门槛。符合的成功记录写入 `resumed: true`。文件目录移动后，若旧报告的 CSV 路径为相对路径，应从原运行目录执行或用绝对输出路径重新开始。线程和批大小本身并非复用匹配条件。[续跑实现](deepogt/cli.py)

## 7. 每个项目脚本的职责

此表逐个列出当前 DeepOGT 项目编写并随 v1.0.0 发布的运行、训练、测试和发布脚本。`env/bin/` 的第三方入口由包管理器安装，`legacy_binaries/` 与 `legacy_unlicensed/` 属于历史材料。

| 脚本 | 入口与职责 | 何时需要修改或检查 |
| --- | --- | --- |
| [install.sh](install.sh) | `bash` 安装入口。解析安装、复用、验证、注册和注销选项，检查清单、创建环境、生成启动器并运行自检。 | 依赖锁、解释器定位、安装和 Shell 注册变更。 |
| [bin/deepogt](bin/deepogt) | 面向用户的启动器。绑定私有环境、资源目录、离线模式、CUDA 与线程。 | 修改启动参数时同步安装器中的启动器模板及代码摘要。 |
| [deepogt/__init__.py](deepogt/__init__.py) | 提供 `__version__`，并用模式验证包装 `_pipeline.resolve_mode`。 | 更新版本或支持的模式时检查。 |
| [deepogt/__main__.py](deepogt/__main__.py) | 将 `python -m deepogt` 转发到 `cli.main`。 | 修改模块级命令入口时检查。 |
| [deepogt/cli.py](deepogt/cli.py) | 参数和向导、外部工具探测、摘要缓存、路径预检、标识映射、续跑、质量和输出。 | 用户命令或 CSV/JSON 契约变化先定位这里。 |
| [deepogt/fasta.py](deepogt/fasta.py) | 流式 FASTA 预检、gzip 内容识别、碱基统计与输入原字节 SHA-256。 | 输入格式、DNA 字符、质量预检或哈希规则变化。 |
| [deepogt/_pipeline.py](deepogt/_pipeline.py) | 搜索组装、决定模式、准备文件、串行执行单组装、缓存 ESM 加载实例、生成质量告警和基础 CSV。 | 编排、临时文件、批执行或告警变化。 |
| [deepogt/_annotate.py](deepogt/_annotate.py) | 外部工具参数与调用、超时、产物定位、组装统计及线程环境助手。 | 注释失败、注释产物变化或工具升级时检查。 |
| [deepogt/_core.py](deepogt/_core.py) | 解析中间 FASTA/GFF、构造蛋白、k-mer 和 RNA 描述符，按模型顺序生成向量。 | 特征定义、列顺序、空特征、跨工具一致性变化。 |
| [deepogt/embedding.py](deepogt/embedding.py) | 蛋白读取、窗口切分、ESM 推理、池化、投影、量化和蛋白组聚合。 | CUDA/Transformers 升级、GPU 显存或 PLM 表征差异。 |
| [deepogt/_model.py](deepogt/_model.py) | 发现与加载 gzip JSON；缓存模型，拼装 LightGBM 输入并执行限幅。 | 资源 schema、描述符兼容、岭回归和打分行为变化。 |
| [training/__init__.py](training/__init__.py) | 标识训练辅助包，使测试可导入训练模块。 | 训练包结构变化。 |
| [training/train_v1.py](training/train_v1.py) | 读冻结数据，过滤旧参考特征，跑五套评估划分、汇总指标和导出 CPU/GPU 权重。 | 重训、指标策略、描述符映射或模型导出变化。 |
| [tests/run_all.sh](tests/run_all.sh) | 调用 shell 语法检查、冒烟、unittest 发现和显式 E2E。 | 调整测试门禁和测试启用条件。 |
| [tests/test_smoke.py](tests/test_smoke.py) | 源码包最基本的版本、帮助和示例存在性。 | 发布入口或示例清单变化。 |
| [tests/test_cli.py](tests/test_cli.py) | 模拟预测器验证参数、严格模式、非有限输出、报告、原子写入和类似 FASTA 后缀的样本匹配。 | CLI 契约或 ID 回归。 |
| [tests/test_install.py](tests/test_install.py) | 安装器/启动器语法和环境、注册/注销、环境解释器、清单验证。 | 安装、shell 或可移植性变化。 |
| [tests/test_modules.py](tests/test_modules.py) | FASTA 哈希、IUPAC、gzip 魔数、低复杂度和嵌入投影/窗口基础行为。 | 小模块规则变化。 |
| [tests/test_pipeline.py](tests/test_pipeline.py) | 真实注释和模型路径。CPU 跑 3 个内置样例，GPU 跑 gzip 样例，还覆盖短输入保留旧 CSV。 | 运行时、工具、模型、资源或依赖变化。 |
| [tests/test_regressions.py](tests/test_regressions.py) | 多项交付回归，包括目标可写性、CSV 安全、递归、质量、续跑和报告错误。 | 修改失败、恢复或批处理路径。 |
| [tests/test_release_contract.py](tests/test_release_contract.py) | 验证版本、必需文件、发布构建检查、六列文档及 Barrnap 程序依赖。 | 包构建、版本和依赖契约变化。 |
| [tests/test_training.py](tests/test_training.py) | 验证特征名到描述符的映射及旧参考特征拒绝。 | 训练特征定义变化。 |
| [tests/test_v1_fixes.py](tests/test_v1_fixes.py) | 验证 sidecar、压缩输入、资源变化使续跑失效、无需参考库和 GPU 自检。 | 修改与这些已修问题相关的核心路径。 |
| [tools/build_release.py](tools/build_release.py) | 检查版本、必需与禁止资产、关键摘要，构建 tar.gz，检查大小并生成归档 SHA-256。 | 调整打包范围、版本、资源或分发规格。 |
| [tools/sign_release.sh](tools/sign_release.sh) | 检查归档 SHA-256，使用项目完整指纹签名，用项目公钥复验，再把公钥、指纹、签名放到校验文件旁。 | 管理签名环境、轮换签名密钥或调整分发流程。 |

主要非脚本文件也参与执行契约。

| 文件或目录 | 用途 |
| --- | --- |
| [environment.yml](environment.yml)、[conda-linux-64.lock](conda-linux-64.lock)、[requirements-gpu.lock](requirements-gpu.lock) | 可读直接依赖、实际安装的 Linux 显式 Conda 锁、GPU pip 哈希锁。 |
| [resources/SHA256SUMS](resources/SHA256SUMS)、[resources/CODE_SHA256SUMS](resources/CODE_SHA256SUMS) | 模型、投影和 ESM 资源摘要，以及安装器、运行代码、依赖锁摘要。 |
| [resources/](resources/)、[ESM-2 目录](models/esm2_t33_650M_UR50D/) | CPU/GPU 模型、`plm_encoder.npz`，以及 ESM 权重、分词器、配置、官方模型卡和 MIT 许可。 |
| [training/feature_layout.json](training/feature_layout.json)、[training/v1_metrics.json](training/v1_metrics.json) | 从冻结矩阵解释列名，保存五种划分的机器可读汇总指标。 |
| [examples/genomes/](examples/genomes/) | 官方集成验证夹具。 |
| [RELEASE_KEY.asc](RELEASE_KEY.asc)、[RELEASE_KEY_ID](RELEASE_KEY_ID) | 发布者公钥及完整指纹，可随包分发。 |
| [LICENSE](LICENSE)、[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)、[CITATION.cff](CITATION.cff) | 软件许可、第三方声明和引用元数据。 |

## 8. 开发、维护与回归验证

开发时从已可运行的源码环境或经签名验证的解压副本开始。用暂存输出路径复现现象，先记录命令、版本、输入哈希、模式和原结果。先定位变化影响哪一层，再选择对应测试。

| 修改场景 | 维护路径 |
| --- | --- |
| 输入发现、命令参数、ID、报告或续跑 | 改 `cli.py`、`fasta.py` 或 `_pipeline.py` 对应边界，跑 CLI、模块和回归测试。新增 ID 情况时同时检查 CSV、报告和重复检测。 |
| 注释工具或质量逻辑 | 在 `_annotate.py`、`_pipeline.py` 和 CLI 之间定位责任。用同一组装比较注释、描述符、警告和预测后，再调整金标准。 |
| 描述符、投影或权重 | 同步检查训练列顺序、描述符编号、CPU/GPU 维数、运行代码、指标和模型摘要。切勿仅凭模型可以加载就判定特征等价。 |
| 依赖、安装器或启动器 | 审阅依赖锁变化。用空目录安装及自检验证，修改生成启动器时同时核对 `install.sh` 内模板、`bin/deepogt` 和哈希。 |
| 交付文档或签名 | 核对发布白名单、当前公钥指纹和包外验签材料。已签名归档内容变动时需要重新构建和签名。 |

运行时代码、安装器或锁文件变更后，仅更新 `CODE_SHA256SUMS` 内相应文件的摘要。模型、投影、ESM 资源变更后更新 `SHA256SUMS` 对应条目。对照旧的摘要清单与文件差异，避免用全量重算把意外变更一并接受。`info` 默认走所选模型的摘要检查和负载探测，`./install.sh --verify-only` 对安装使用的两份清单做整体校验。资源摘要缓存位于 `$XDG_CACHE_HOME/deepogt/sha256.json`，变量未设时用 `~/.cache`。缓存键含解析后的路径、大小和修改时间。可用 `--verify-resources` 或 `--verify-only` 减少对缓存的依赖。

```bash
# 定点测试 CLI
PYTHONDONTWRITEBYTECODE=1 ./env/bin/python -m unittest discover \
  -s tests -p 'test_cli.py' -v

# 快速回归
DEEPOGT_E2E=0 bash tests/run_all.sh

# 正式 CPU 集成门禁
DEEPOGT_E2E=1 bash tests/run_all.sh

# 加上 GPU 集成门禁，按服务器情况调整设备号
CUDA_VISIBLE_DEVICES=1 DEEPOGT_E2E=1 DEEPOGT_E2E_GPU=1 bash tests/run_all.sh

# 对已安装或刚解包的源码做校验
sha256sum -c resources/CODE_SHA256SUMS
sha256sum -c resources/SHA256SUMS
python3 tools/build_release.py --check
```

当前测试 runner 若未显式导出 `DEEPOGT_E2E=1`，子进程可能报告 E2E 跳过。发版记录应保留真实 CPU/GPU 预测的执行行和统计，冒烟用例在脚本里另行执行并可能被 unittest 发现再执行。官方 CPU 金标准为 `87.2291 / 24.2559 / 20.4650 °C`，GPU gzip 样例为 `83.7662 °C`。测试有容差，参见 [真实管线测试](tests/test_pipeline.py)。排查数值漂移时区分重训练、模型文件、工具版本、输入字节和特征实现这五类变化。

## 9. 重训与证据边界

`training/train_v1.py` 的 `--workdir` 指向内部训练数据工作目录。它预期 `v6/data/labels.tsv`、`v6/data/splits/<split>.tsv`、`v6/data/features/plm512.npy`，以及 `compact_ref_work/X63.npz` 和 `X40.npz`。文件布局与列次序见 `training/feature_layout.json`。发布包提供脚本、特征布局和汇总指标。原始标签与逐样本预测按项目内部数据管理。

训练读取预先计算的特征，通过布局从 63/40 列中去掉 `F_` 参考注释特征，得到 35/12 项。训练对低于等于 20 °C 与高于等于 60 °C 的标签加权。CPU 直接训练 LightGBM，GPU 先用训练集内部的四折交叉拟合得到岭回归训练列，再和 512 维 PLM、12 项描述符拼接训练 LightGBM。评估在 random、genus、family、phylum 和 ANI 五套冻结划分上分别拟合。实际出包的权重来自属级留出划分的训练部分。训练脚本会按组装 ID 对齐划分表，但特征矩阵和标签的行位置由输入契约保证，换数据时应独立核对组装 ID 与行顺序。[训练代码](training/train_v1.py) · [冻结布局](training/feature_layout.json)

内部有对应冻结数据时，可先将输出放入独立目录用于比较。

```bash
./env/bin/python -m training.train_v1 \
  --workdir /path/to/internal-training-workdir \
  --output-dir /path/to/staged-training/model \
  --metrics /path/to/staged-training/metrics.json \
  --threads 8
```

发布指标的属级留出训练/测试规模为 10,204/2,548，冻结矩阵上 CPU RMSE 4.067 °C、GPU RMSE 3.357 °C。这个数字描述整批样本的预测误差。正式汇总的 RMSE 区间来自按组装重采样，单样本仍只输出温度点估计。嗜冷和超嗜热样本量小，跨门留出的整体性能也下降，应分别看分层误差。[指标文件](training/v1_metrics.json)

训练矩阵与运行中即时注释是两个需要核对的入口。交付复核以同一发布权重精确复算了冻结矩阵结果，并用少量有标签 FASTA 做配对。4 例中有 1 例出现约 1.425 °C 的部署差值，该例单独替换 RNA GC 特征即可复现差值。官方另一样例只重排 contig 时观测到约 0.168 °C 漂移，单改换行时结果不变。这两项是定位测试。升级注释或特征代码时，宜按同一组装保留原 FASTA、注释产物统计、冻结特征值和实际输出，再做跨属及温区分层的配对比较。

## 10. 维护场景与诊断顺序

| 症状 | 优先检查 |
| --- | --- |
| 启动提示缺少 `env/bin/python` | 回到解压目录执行 `./install.sh --no-register`。确认操作系统、Conda、仓库目录可写及锁文件可用。 |
| 自检显示工具未就绪 | 查看 `info --json` 的 `tools` 和 `resource_errors`。使用正式启动器以绑定 `env/bin`，检查 Prodigal、Barrnap、tRNAscan-SE 和 DIAMOND。 |
| GPU 模式报无 CUDA、OOM 或投影错误 | 先跑 `info --gpu --json`，分别核对驱动、可见设备、GPU 依赖、ESM 权重和投影文件。推理显存不足时尝试减小 `--batch-size`。 |
| 目录明明有输入但无样本 | 核对后缀、子目录是否需要 `--recursive`、sidecar 是否被过滤。直接传单个组装可验证内容分支。 |
| 样本结果缺失或只有部分行 | 先看 JSON 每行的 `error` 与 `failed`。检查是否违反 FASTA 预检、重复 ID、注释失败或少于 100 条蛋白。需要整批成功才落 CSV 时用 `--strict`。 |
| 续跑没有命中 | 核对旧报告指向的 CSV 是否仍在、输入原始字节是否变化、是否换了 CPU/GPU、代码或资源，以及样本 ID 是否一致。 |
| 同一组装预测偏移 | 对照输入与资源 SHA-256、模式和依赖版本。然后检查 contig 排序、RNA 检出和描述符。CPU 与 GPU 分开比对。 |
| 资源摘要不一致 | 优先用 `./install.sh --verify-only` 定位文件。使用正确的签名归档恢复，开发改动则按第 8 节更新相关清单。 |
| 需要异常堆栈或临时空间 | 在本机诊断时加 `DEEPOGT_DEBUG=1`。`TMPDIR` 可指向可写且有空间的目录。每个组装的临时注释日志会随工作区清理，排查注释细节时可在开发环境重现并保存受控诊断产物。 |

## 11. 发布到可交付资产

1. 对照源码版本、依赖锁和模型资料，完成相应回归、真实 CPU/GPU 测试以及包内清单核验。运维负责人保管私钥材料并确认项目 `RELEASE_KEY_ID` 与发布公钥匹配。
2. 在独立暂存目录构建，并在有对应私钥的签名环境调用签名器。构建允许列出固定文件并扫描若干指定资源、测试和训练目录。发布时核实实际归档成员，尤其是新加入这些目录的文件。检查器 `--check` 覆盖必需项和部分关键摘要，完整安装清单仍用 `./install.sh --verify-only` 核验。
3. 用独立验签环境导入发布公钥，对签名的完整指纹及归档 SHA-256 做复验。解包后运行 `./install.sh --verify-only`，再按交付测试检查安装、自检和示例。
4. 交付归档、`.sha256`、`.sha256.asc`、`RELEASE_KEY.asc` 与 `RELEASE_KEY_ID`。经可信渠道同时告知接受方完整公钥指纹。发布密钥轮换时，更新仓库中的公钥及指纹，重新构建并签名，再复验归档内外公钥一致。

```bash
stage="$(mktemp -d)"
python3 tools/build_release.py --output "$stage/deepogt-v1.0.0.tar.gz"
bash tools/sign_release.sh "$stage/deepogt-v1.0.0.tar.gz.sha256"
```

签名器优先使用 `DEEPOGT_SIGNING_HOME` 指定的非空路径。没有显式指定时，如果默认专用目录已存在，就选用该目录。默认目录是 `$XDG_DATA_HOME/deepogt/release-signing`，`XDG_DATA_HOME` 未设置时为 `$HOME/.local/share/deepogt/release-signing`。专用目录内的 `gnupg/` 与 `passphrase` 由签名账号在仓库外管理。两种专用目录的启用条件都不满足时，签名器使用已配置的普通 GPG 环境。交付随附公钥、指纹与签名。本手册作为当前签名版本的独立使用与维护指南提供。下次打包如需随包附带，应在构建清单中登记并重新签名。参见 [发布工具说明](tools/README.md) 和 [交付说明](DELIVERY.md)。
