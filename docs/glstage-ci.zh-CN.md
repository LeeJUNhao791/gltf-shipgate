# 用已发布 glstage 接入运行时预览门禁

[English](glstage-ci.md)

[GLB 运行时预览工作流](../.github/workflows/glstage.yml) 在 PR 和推送到 `main` 时运行，
使用已发布的 **glstage 0.1.0-preview.1**，独立于现有 Python 静态检查。
Python 使用者无需安装 Node 依赖。这是自己维护项目的真实接入，不是第三方采纳。

## 什么情况会阻断变更

| 独立检查 | 输入 | 检查通过条件 |
| --- | --- | --- |
| `glstage / asset-gate` | 原样的 `examples/ribbed-bracket.glb` | CLI 退出码 0、原生 `pass`、保留七张 PNG，输入和报告哈希一致 |
| `glstage / expected-controls` | 同一支架的副本：原样、损坏 magic、未知必需扩展 | 严格得到 0/`pass`、1/`fail`/`content`、2/`unable`/`unsupported`，并保留报告 |

真实资产门禁会原样传播内容失败（1）和无法判断（2），使 CI 步骤失败。
没有 `continue-on-error`，也不把 `unable` 当通过。控制检查只有在刻意构造的
负例返回预期非零结果时才通过；它显示绿色不代表损坏资产通过了真实门禁。
工作流不会自行修改分支保护规则，维护者可在 GitHub 设置中选择必需检查。

支架是已有的真实 OpenCascade CAD 导出，SHA-256：
`f03e4ea258ee833b745003156564cd8f1314cef8c6813b56cb6271c1506580cb`。
[来源清单](../examples/provenance.json) 保留原仓库、版本和坐标转换信息，
[CAD-LICENSE](../examples/CAD-LICENSE) 保留 MIT 声明。原有 `synthetic-*.glb`
继续作为合成静态检查示例。运行时控制只生成在 `reports/` 下，绝不覆盖或改写原支架。
未知扩展声明只是“不支持输入”的控制，不是真实压缩模型或解码器验证。

## 在仓库根目录复现

使用 Node **22.14.0**、npm **10.9.2**。[CI 私有依赖目录](../.github/glstage/package.json)
下载确切的 release TGZ。锁文件通过 SHA-256 SRI 绑定 TGZ，并固定 Playwright
**1.65.2**、playwright-core **1.65.2**、Three.js **0.187.0** 和相应 registry
完整性哈希。release TGZ 的 SHA-256：
`a491fc1b65cb24b5cec155065d1a0640ff70abc6cb0b9b503cb09a5df78de6da`。
安装时禁用依赖包生命周期脚本。

Linux/macOS shell（Linux 浏览器准备会安装系统依赖）：

```sh
npm ci --prefix .github/glstage --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.github/glstage/.browsers"
node .github/glstage/node_modules/playwright/cli.js install --with-deps chromium --only-shell
node .github/glstage/check.mjs examples/ribbed-bracket.glb reports/glstage/local-asset
node --test .github/glstage/controls.test.mjs
```

Windows PowerShell：

```powershell
npm ci --prefix .github/glstage --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD/.github/glstage/.browsers"
node .github/glstage/node_modules/playwright/cli.js install chromium --only-shell
node .github/glstage/check.mjs examples/ribbed-bracket.glb reports/glstage/local-asset
node --test .github/glstage/controls.test.mjs
```

再次运行时，把 `local-asset` 换成新输出名称；控制测试每次自动创建新目录。
runner 使用原始位置参数和 `--out` 调用已安装 CLI，核对保存的证据后保留真实退出码。
也可直接运行未修改的 CLI：

```sh
node .github/glstage/node_modules/glstage/bin/glstage.js examples/ribbed-bracket.glb --out reports/glstage/direct-cli
```

依赖安装和浏览器准备需要网络。安装与运行必须使用相同的
`PLAYWRIGHT_BROWSERS_PATH`。资产渲染限制在本机回环地址和包内资源，报告记录
外部请求；这不表示已关闭电脑网卡。无需 API key、付费模型服务或 LLM。

## 保留的证据和边界

每次门禁保留原始 `stdout.json`、`stderr.log`、`process.json`（实际命令和退出码），
以及原生 `report/report.json`、`report.html` 和渲染完成时的 `views/*.png`。
控制测试还保留生成的输入副本和来源清单。CI 用 `always()` 上传 `reports/glstage/`，
失败时也保留可用的安装日志与报告，保留期 14 天。下载并完整解压 artifact 后再打开
HTML，图片与页面的相对目录须保持在一起；报告可离线打开。

预览使用固定 headless Chromium 和 SwiftShader 软件渲染。通过表示这个固定场景
成功加载并得到七个视图，不表示预期外观、实体 GPU/设备兼容、动画播放或引擎验收。
原有尺寸和资源静态契约继续由 Python 工作流独立检查。本地复现不能证明托管 PR CI
已经执行，需查看确切 PR 的检查记录。

## 闭环修复与 7 视图 PR 对比（`--repair-plan` + `glstage-diff`）

Python [静态检查工作流](../.github/workflows/ci.yml) 会离线验证
`gltf-shipgate check --repair-plan` 在 `examples/ribbed-bracket.glb`（通过，
`needs_repair: false`）与 `examples/synthetic-floating.glb`（预期失败并输出
`repair-plan.json`）上的表现，并运行 [examples/repair-loop/](../examples/repair-loop/README.md)
闭环示例：

- [run-repair-loop.py](../examples/repair-loop/run-repair-loop.py)：离线演示脚本，
  生成合成异常 GLB、产出 `repair-plan.json`（退出码 `1`）、在不改写原文件的前提下应用
  确定性场景根节点变换生成新 GLB，并重新检查通过（退出码 `0`）。
- [pr-gate.yml.example](../examples/repair-loop/pr-gate.yml.example)：可复用的
  GitHub Actions PR 门禁模板，串联 `gltf-shipgate --repair-plan` 与 `glstage` /
  `glstage-diff`（输出 `diff.json` 与 `pr-comment.md`，需 `glstage >= 0.1.0-preview.2`）。
  仓库当前线上 `.github/workflows/glstage.yml` 仍固定在已发布的 `v0.1.0-preview.1`
  tarball，待 `v0.1.0-preview.2` 发布后再升级。
