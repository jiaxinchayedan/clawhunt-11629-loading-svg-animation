# 数据加载过程加载动画 · 题目仓库

一道「加载动画 · Visual Coding SVG 与动画 · 中等」的题：原始需求、输入素材、参考成品、验收 rubric 四部分齐全，另附素材来源与授权。

## 目录

题目内容全部在 `task/` 下：

| 路径 | 内容 |
| --- | --- |
| `task/01-brief/需求原文.md` | 原始需求：五轮沟通与 R1–R6 |
| `task/02-inputs/` | 输入素材：阶段耗时 CSV、终态参考图 |
| `task/03-reference/` | 参考成品：可运行页面与构建启动说明 |
| `task/04-rubric/` | 验收 rubric 与判定脚本 |
| `task/05-licenses/来源与授权.md` | 逐文件来源与授权 |
| `task/tools/seedstages.py` | 合成阶段数据与环形脚本 |

## 运行

- 双击 `task/03-reference/index.html`；或
- 在 `task/` 目录下执行 `python -m http.server 4173 --directory 03-reference`，再访问 `http://127.0.0.1:4173/`。

零构建、零外链。`python task/tools/seedstages.py` 可重新合成数据与 `src/ringloader.js`（固定种子，结果与仓库内逐字节一致）。

## 判定

在 `task/` 目录下执行 `python 04-rubric/check.py`（需要 Python 3 与 Playwright 含 Chromium：`pip install playwright`、`playwright install chromium`；缺依赖时脚本打印安装命令并以非零退出码结束）。逐条打印 PASS/FAIL 与实测值，任一条失败退出码非零。

## 说明

全部素材与代码为本单自造，详见 `task/05-licenses/来源与授权.md`。不包含视频导出与移动端适配。
