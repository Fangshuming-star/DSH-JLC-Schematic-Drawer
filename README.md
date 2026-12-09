# dsh-jlc-schematic-drawer

DeepSeek Harness 插件：给 AI 绘制嘉立创EDA专业版原理图的**验收闸**。

- 内置零依赖审核引擎 `schopt`（engine/），读 `.esch2` / `.eprj3` / `.eprj2` / `.epru`
- Agent 工具 `jlc_schematic_verify`：返回 verdict / score / 硬软违规 / 逐条建议
- 界面上板：对话下方面板显示分数与问题，可设通过分、自动继续、看图确认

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
| `threshold` | 85 | PASS 最低分（硬违规必须为 0） |
| `autoProceed` | true | 达标即放行，不打断等待 |
| `allowReview` | false | 先看图再放行 |

环境变量 `JLC_SCH_PYTHON` 可指定 Python 解释器（默认 `python`）。

## 目录

```
package.json  cordis.patch.yml  index.js  client.js
locale/{en,zh}.json  icon.svg  docs/{DETAIL.md,preview.svg}
engine/schopt/**         # 审核引擎（从主仓同步）
RELEASE.md               # 发版/上市场步骤
```

## 许可

MIT
