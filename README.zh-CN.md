# gltf-shipgate

[English](README.md) · Python 3.11+ · MIT · 0.1.0a3

[![CI](https://github.com/LeeJUNhao791/gltf-shipgate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/gltf-shipgate/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LeeJUNhao791/gltf-shipgate?include_prereleases)](https://github.com/LeeJUNhao791/gltf-shipgate/releases)
[![MIT License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

用一份明确合同检查静态 GLB：尺寸、贴地、场景原点与包围盒中心的关系、
三角形、估算 draw call 和纹理内存。每项 JSON 结果包含实测值、预期值和
通过/失败状态。核心使用 Python 标准库，检查资产时不访问网络。

![实际运行 pass、fail、unable 三态 CLI 的15秒剪辑文字演示](docs/assets/terminal-demo.gif)

[实际命令、耗时与合成输入哈希](docs/demo.md)。这是 15 秒剪辑文字演示，
不是实时录屏，也不是引擎交付验收。

![静态合同检查报告卡](docs/assets/report-card.svg)

通过只代表已支持的静态指标满足所选合同，不代表引擎导入成功、视觉质量、
GPU 性能、碰撞体、LOD 或制造验收。

## 安装与运行

```sh
python -m pip install .
python -B -m gltf_shipgate check examples/ribbed-bracket.glb --contract examples/ribbed-bracket.contract.json
python -B -m gltf_shipgate check examples/synthetic-box.glb --contract examples/box.contract.json --out new-report
python -B -m gltf_shipgate check examples/synthetic-floating.glb --contract examples/box.contract.json --repair-plan
```

安装后也可用 `gltf-shipgate` 命令。必须指定合同，没有隐藏的引擎预设。
安装需要构建工具；检查与测试本身无需第三方运行依赖。

| 退出码 | JSON 状态 | 含义 |
| --- | --- | --- |
| 0 | `pass` | 已支持的全部明确检查通过 |
| 1 | `fail` | 测量完成，但有合同指标超限 |
| 2 | `unable` | 输入无效、不支持或不可读，合同无效、路径不安全或输出失败；不能据此认定通过 |

三类结果的标准输出都是确定性 JSON，`exit_code` 与进程退出码一致。
`unable` 不提供测量值或“已通过”检查。`--out` 只创建新目录，输出
`report.json`、`report.md`、`report-card.svg`。已有文件、目录及空目录均拒绝
覆盖；父目录必须已存在。不会修改资产。写入时若存储失败，可能留下本次
新建的部分目录；重试需另选输出路径。

### 确定性修复计划（`--repair-plan`）

添加 `--repair-plan` 可在标准输出 JSON 中附带确定性的 `repair_plan` 对象（配合
`--out` 时同时写入 `repair-plan.json`），且始终不修改输入 GLB。检查通过时输出
`needs_repair: false` 与空 `actions`；`unable` 结果不生成修复计划（`null`）。
检查失败时按顺序输出精确数值修复动作（`uniform_scale`、`non_uniform_scale`、
`translate_y`、`translate_xz`、`decimate_mesh`、`merge_primitives`、
`downscale_textures`、`reduce_file_size`），便于自动化或 AI 3D 代理消费：

```json
{
  "schema_version": "1.0",
  "needs_repair": true,
  "actions": [
    {
      "id": "translate-y",
      "check": "ground_min_y_m",
      "severity": "error",
      "target": "scene_root",
      "operation": "translate_y",
      "parameters": {
        "delta_y": -0.2,
        "measured_min_y_m": 0.2,
        "target_min_y_m": 0.0
      },
      "rationale": "World min Y (0.2 m) is outside [-1e-06, 1e-06] m; translate scene along Y by -0.2 m."
    }
  ]
}
```

## 合同含义

完整例子见 [box.contract.json](examples/box.contract.json)。版本 1 所有字段
都必须提供，未知字段、重复 JSON 键、布尔值冒充数字、NaN/无穷和反向区间
均拒绝。合同限制为 64 KiB、UTF-8 无 BOM。预算是 0 至
9,007,199,254,740,991 的整数。

| 字段 | 检查方式 |
| --- | --- |
| `dimensions_m.expected` / `tolerance` | 世界包围盒 X/Y/Z 尺寸与预期之差逐轴不超过容差；预期为正数，容差非负 |
| `ground_min_y_m.min/max` | 世界最低 Y 位于闭区间内 |
| `origin_to_center_m.min/max` | 从场景世界原点到世界包围盒中心的向量，逐轴位于闭区间内 |
| `budgets.max_triangles` | 当前场景展开后的三角形，重复网格实例分别计数 |
| `budgets.max_draw_calls` | 按当前场景每个图元实例一次 draw call 估算；运行时批处理/可见性可能不同 |
| `budgets.max_texture_dimension` | 所有声明的内嵌图像（包括未使用者）的最大边长 |
| `budgets.max_texture_vram_bytes` | PolyBudget 逐图估算字节数后求和，PNG/JPEG 位深的计算依据见下文 |
| `budgets.max_file_bytes` | GLB 文件字节数 |

每张 PNG/JPEG 使用 `int(round(width * height * B * (4.0 / 3.0)))`，
先逐图取整，再对这些整数求和。**16 位 PNG 的 B=8.0 字节/像素**
（RGBA16）；**其余 PNG/JPEG 的 B=4.0**（RGBA8）。`4.0 / 3.0` 是 mip 链
估算系数；Python `round` 取最近整数，正好一半时取偶数。因此 4×8 的
8 位 PNG 估算为 171 字节，16 位 PNG 为 341 字节；各声明两张图时分别为
342、682 字节。这是基于图像头的估算，不是 GPU 实际分配测量。

单位固定为 **glTF 米、Y 向上、世界 X/Y/Z**，不会套用 CAD 的 Z 向上尺寸。
这里的 **Pivot 策略**明确指“场景原点到包围盒中心”，不猜测作者的节点
Pivot，不移动模型，也不认为所有偏心资产都错误。材质数量仅作信息，缺少
roughness/normal 纹理本身不是错误。未实现碰撞体、LOD、光照合同字段。

## 复用与边界

直接固定内置 MeshLint 的世界坐标几何解析，以及 PolyBudget 的资源和图像头
分析源码；不依赖相邻仓库、绝对 `sys.path`、解码器下载或外部命令。
来源版本与 SHA-256 见 [source-manifest.json](docs/source-manifest.json)，完整
MIT 声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

- 支持单个内嵌 BIN 的静态 GLB 2.0、三角形列表/条带/扇形、float32 POSITION、
  无符号索引、受支持的稀疏 accessor、列主序仿射矩阵、嵌套 TRS。
- 不同节点可复用同一 mesh，计数和包围盒展开实例。调用解析器之前，先在线性
  遍历中验证所有节点（包括未使用节点）构成严格树集合：索引有效、无重复
  子节点、单父节点、无环。同一根节点仍可被不同场景使用。原因见
  [组合验证的安全补充](docs/combination-proof.md#node-forest-safety-follow-up)。
- 仅支持内嵌 PNG/JPEG 图像头或 base64 图像 data URI，不完整解码像素。
- 扩展声明仅允许 `KHR_materials_unlit`；未知扩展也不能静默判通过。
- 动画、骨骼、morph、Draco/Meshopt、量化几何、GPU instancing、KTX2/WebP、
  外部资源、`.gltf` JSON 均不支持，返回 2。不会拿压缩资产的 accessor
  声明数量充当已解码包围盒。
- 保留 MeshLint 的 64 MiB、展开 100 万三角形、300 万顶点限制。
  两个解析器计数或输入指纹不一致也返回 2。

拒绝外部图像/缓冲 URI、符号链接、Windows reparse point 及其父路径。
报告保留哈希和数字合同/测量，不写入主机路径、文件名或任意资产元数据。
这是有限的静态检查，不是完整 glTF schema 校验器，也未承诺抵抗一切文件系统
并发替换攻击。

## 示例与来源

所有路径位于 `examples/`：

| 输入 / 合同 | 退出码 |
| --- | --- |
| `ribbed-bracket.glb` / `ribbed-bracket.contract.json` | 0 |
| `synthetic-box.glb` / `box.contract.json` | 0 |
| `synthetic-box.glb` / `1000x-mismatch.contract.json` | 1 |
| `synthetic-floating.glb` / `box.contract.json` | 1 |
| `synthetic-box.glb` / `over-budget.contract.json` | 1 |
| `synthetic-unsupported.glb` / `box.contract.json` | 2 |

真实支架来自已有、自行设计、MIT 许可的 OpenCascade 导出，字节原样保留。
CAD 尺寸为 57/29/35 mm；转换后的 **GLB** 为 **0.057/0.035/0.029 m**。
合同允许已知角点原点，没有修复模型，也不是本次重新生成 CAD、AI 生成资产、
硬件测量或上游采用。其余是明确标记的合成对照，unsupported 文件只有故意
加入的 Draco 声明，不能当成真实压缩/成功解码样本。

输入哈希与来源见 [provenance.json](examples/provenance.json)。
[组合验证](docs/combination-proof.md) 保留了 MeshLint 默认偏心检查返回 1、
PolyBudget 资源检查返回 0 的差异，以及统一明确合同的价值。

## Stdio MCP 服务（`shipgate-mcp`）

AI 3D 建模代理（如 `sculta`、Blender MCP、Claude Code 或 Cursor）可通过标准 JSON-RPC 2.0 stdio 在不修改原资产的前提下调用几何门禁与 7 视图视觉对比：

```sh
python -B -m gltf_shipgate.mcp_server
# 或安装后直接执行：
shipgate-mcp
```

提供两个严格只读工具：

- `shipgate_audit_and_plan(asset_path, contract_path, include_repair_plan=True)`：返回静态几何/预算检查结果与确定性 `--repair-plan` 修复步骤。
- `glstage_render_diff(before_report_dir, after_report_dir)`：在隔离临时目录中调用 `glstage-diff` 并返回 7 视图视觉差异 JSON 与 `pr-comment.md`（若本机未安装 `glstage-diff` 则诚实返回 `status: "unable"`）。

## 验证

独立的[已发布 glstage 运行时预览门禁](docs/glstage-ci.zh-CN.md)会在 PR 中检查
已有真实 CAD 示例，失败也保留报告；预期负例控制与真实资产门禁分开运行。

```sh
python -B -m unittest discover -s tests -v
python -B -m examples.generate new-example-directory
python -B scripts/validate.py --python312 /path/to/python3.12 --python313 /path/to/python3.13 --evidence /path/to/new-evidence-directory
```

验证脚本保留实际命令、工作目录、退出码、耗时、完整输出、输入前后哈希、
wheel/sdist 哈希、安装后模块位置，并从源码目录之外用隔离模式运行已安装
wheel。构建依赖仅装入专用证据环境；检查资产不联网。不要提交本机路径日志
和这些环境。见 [验证结果](docs/validation.md) 与
[实施计划](docs/implementation-plan.md)。

本地 Windows 验证覆盖 Python 3.12/3.13。[托管 CI](https://github.com/LeeJUNhao791/gltf-shipgate/actions/runs/47843322701)
的 Ubuntu × Python 3.11/3.12/3.13 共 3 项任务已通过，包含 22 项测试、
分发包构建与从已安装 wheel 检查真实 CAD 示例。未运行托管 Windows CI
或引擎导入；PATH 中未发现可信 Godot，没有帧率或 GPU 内存保证。

贡献、问题反馈和限制说明见 [CONTRIBUTING.md](CONTRIBUTING.md)、
[SECURITY.md](SECURITY.md)、[CHANGELOG.md](CHANGELOG.md)、[LICENSE](LICENSE)。
