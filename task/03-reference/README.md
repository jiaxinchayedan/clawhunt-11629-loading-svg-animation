# 参考成品 · 数据加载过程加载动画

零构建、零外链的静态页面：原生脚本 + SVG DOM + Web Animations API，没有第三方运行时库，页面运行时不发任何外部请求，字体只用系统字体。

实测浏览器：Chromium 147（Playwright 自带）。阶段条填充依赖 SVG rect 的 CSS `width` 动画，Firefox 与 Safari 未验证。

## 全新克隆后的第一步

把仓库克隆到一个新建的空目录后，不需要安装任何东西，直接用下面两种方式之一打开页面。

| 方式 | 操作 |
| --- | --- |
| 双击 | 用浏览器打开 `03-reference/index.html`（file://） |
| 本地服务 | 在 `task/` 目录下执行 `python -m http.server 4173 --directory 03-reference`，再访问 `http://127.0.0.1:4173/` |

## 构建

没有构建步骤。页面数据与环形实现由 `tools/seedstages.py` 合成，生成物已随仓库提交，不需要重跑：

```
python tools/seedstages.py
```

重跑后 `02-inputs/load_stages.csv` 与 `03-reference/src/ringloader.js` 与仓库内的版本逐字节一致（固定种子）。`src/stagebar.js`、`src/pauseframe.js`、`assets/style.css`、`index.html` 为手写文件。

## 判定

在 `task/` 目录下执行：

```
python 04-rubric/check.py
```

依赖：Python 3 与 Playwright（含 Chromium）。没有的话先装：

```
pip install playwright
playwright install chromium
```

脚本会自行起一个本地服务，分别用 file:// 与 http:// 打开页面逐条判定；任一判据失败时退出码非零。缺 Playwright 时脚本不会跳过页面类判据，而是打印上面两条安装命令并以非零码退出。

## 页面怎么用

- 打开后自动播放一遍：环形描边随进度伸长并旋转，四个阶段在阶段条里依次填满，百分比与累计时长同步。
- 「暂停」把环形朝向、描边长度、条宽、百分比冻结在当前帧；「播放」从当前帧接着走；「重播」从头开始。
- 播完停在 100% 的终态，不循环。
- 每段下方是阶段名与中位耗时，再下一行是三次采样的小图例：三个点按本段采样值落点，实心的是中位数。
- 鼠标悬停（或键盘聚焦）任一阶段段，段上方弹出提示框，显示阶段名、中位耗时与三次采样值。

## 文件

| 文件 | 作用 |
| --- | --- |
| `index.html` | 页面骨架与脚本加载顺序 |
| `assets/style.css` | 版式与配色（系统字体） |
| `src/ringloader.js` | 阶段数据 + 环形实现：刻度、轨道、辉光、描边、读数（由 `tools/seedstages.py` 合成） |
| `src/stagebar.js` | 阶段条：条宽按中位耗时分配，段间留缝，填充宽度动画，头部标记，状态图标，采样小图例 |
| `src/pauseframe.js` | 冻结帧控制器：入场、播放、暂停、重播、定位、读数、提示框 |
