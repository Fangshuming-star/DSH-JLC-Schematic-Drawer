# dsh-jlc-schematic-drawer

DeepSeek Harness 插件：给 AI 绘制嘉立创EDA专业版原理图的**验收闸**。

- 内置零依赖审核引擎 `schopt`（engine/），读 `.esch2` / `.eprj3` / `.eprj2` / `.epru`
- Agent 工具 `jlc_schematic_verify`：返回 verdict / score / 硬软违规 / 逐条建议
- 界面面板：左侧栏入口，图形化分区显示分数/通过分/设置/问题/预览/项目记录

## 给 AI 的闭环约定

`AGENTS.md` 写了强制流程：画完→`jlc_schematic_verify`→有硬违规就取 `jlc_schematic_todos` 逐条修→勾销→再核查，达标才继续。

## 安装

```bash
# 本地目录
dsh plugin add ./plugin      # 或在 DSH「插件 → 添加插件」选本目录
```

打包与发布见 `RELEASE.md`。

## 配置

面板里可直接改，持久化在 `$DSH_HOME/jlc-schematic-drawer/state.json`：

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `threshold` | 95 | PASS 最低分（硬违规必须为 0） |
| `autoProceed` | true | 达标即放行，不打断等待 |
| `allowReview` | false | 先看图再放行 |

环境变量 `JLC_SCH_PYTHON` 可指定 Python 解释器（默认 `python`）。

## 配合 AI 使用的提示词

- `prompts/通用-画原理图必用插件.md`：任何会话开头贴一次，AI 画图即走核查闭环。
- `prompts/RevE-17页修复提示词.md`：针对 RevE 项目的逐页修复指令（含基线数据与修法）。

## 目录

```
package.json  cordis.patch.yml  index.js  client.js
locale/{en,zh}.json  icon.svg  docs/{DETAIL.md,preview.svg}
engine/schopt/**         # 审核引擎（完整源码，可独立运行）
engine/tests/            # 引擎单元测试（68 个用例）
engine/testdata/         # 样本工程（drv8701e）
engine/docs/             # 规则表 / manifest schema / 方案说明
engine/README.md         # 引擎自身的说明与 CLI 用法
RELEASE.md               # 发版/上市场步骤
AGENTS.md                # AI 必须遵守的核查闭环
```

## 配合 AI 使用的提示词

- `prompts/通用-画原理图必用插件.md`：任何会话开头贴一次，AI 画图即走核查闭环。
- `prompts/RevE-17页修复提示词.md`：针对 RevE 项目的逐页修复指令（含基线数据与修法）。

## 目录（旧）


```
package.json  cordis.patch.yml  index.js  client.js
locale/{en,zh}.json  icon.svg  docs/{DETAIL.md,preview.svg}
engine/schopt/**         # 审核引擎（从主仓同步）
RELEASE.md               # 发版/上市场步骤
```

## 许可

MIT
