#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合成加载阶段耗时数据，并吐出页面可直接加载的环形脚本。

固定种子 SEED 合成 4 个阶段 × 3 次采样的耗时（毫秒）：
  1) 02-inputs/load_stages.csv —— 字段 stage,label,attempt,ms
  2) 03-reference/src/ringloader.js —— 阶段数据（中位时长、累计起点与终点）
     加环形描边的 SVG 实现，页面用 <script src> 直接加载，不 fetch 本地文件。

数值全部由本脚本合成，不是任何真实接口的耗时。

用法：
  python tools/seedstages.py              # 写到脚本所在 task/ 目录
  python tools/seedstages.py --out DIR    # 写到 DIR 下的同名相对路径
  python tools/seedstages.py --check      # 只打印将要写出的内容，不落盘
"""

import argparse
import csv
import io
import json
import random
from pathlib import Path

SEED = 20261223
ATTEMPTS = 3
STEP_MS = 10

# (stage, label, 采样下限 ms, 采样上限 ms)，区间为闭区间，步长 STEP_MS
STAGE_SPECS = [
    ("connect", "连接", 480, 800),
    ("auth", "鉴权", 700, 1100),
    ("fetch", "取数", 1700, 2400),
    ("render", "渲染", 1200, 1800),
]

CSV_REL = "02-inputs/load_stages.csv"
JS_REL = "03-reference/src/ringloader.js"

RING_JS_TEMPLATE = r"""/*
 * ringloader.js —— 本文件由 tools/seedstages.py 合成（种子 __SEED__），请勿手改。
 * 要改数据就改 tools/seedstages.py 后重跑。
 * 内容：① 四个阶段的中位耗时数据（window.LOAD_STAGES）；
 *       ② 环形描边的 SVG 实现（window.RingLoader）。
 * 环形用 stroke-dasharray 改描边长度、用 rotate 改朝向，两者由同一条
 * Web Animations API 动画按进度驱动，不使用 canvas 与位图。
 */
(function (global) {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';

  var LOAD_STAGES = {
    seed: __SEED__,
    ranges: __RANGES__,
    stages: __STAGES__,
    totalMs: __TOTAL__
  };

  var RING = { radius: 100, strokeWidth: 16, startDeg: -90, sweepDeg: 720 };

  function el(name, attrs, text) {
    var node = document.createElementNS(SVG_NS, name);
    Object.keys(attrs).forEach(function (key) {
      node.setAttribute(key, attrs[key]);
    });
    if (text !== undefined && text !== null) {
      node.textContent = text;
    }
    return node;
  }

  function create(layer) {
    var track = el('circle', { id: 'ring-track', 'class': 'ring-track', cx: 0, cy: 0, r: RING.radius });
    var arc = el('circle', { id: 'ring-arc', 'class': 'ring-arc', cx: 0, cy: 0, r: RING.radius });
    var pct = el('text', { id: 'pct', 'class': 'pct', x: 0, y: 8, 'text-anchor': 'middle' }, '0%');
    var now = el('text', { id: 'stage-now', 'class': 'stage-now', x: 0, y: 40, 'text-anchor': 'middle' }, '');
    layer.appendChild(track);
    layer.appendChild(arc);
    layer.appendChild(pct);
    layer.appendChild(now);

    var circumference = 2 * Math.PI * RING.radius;
    var c = circumference.toFixed(3);
    var endDeg = RING.startDeg + RING.sweepDeg;
    var anim = arc.animate([
      { strokeDasharray: '0 ' + c, transform: 'rotate(' + RING.startDeg + 'deg)' },
      { strokeDasharray: c + ' 0', transform: 'rotate(' + endDeg + 'deg)' }
    ], { duration: LOAD_STAGES.totalMs, fill: 'both', easing: 'linear' });
    anim.pause();
    anim.currentTime = 0;

    function setProgress(progress) {
      // 进度为 0 时圆头线帽会画出一个点，这里直接隐藏描边
      arc.style.opacity = progress > 0 ? '1' : '0';
    }

    function setReadout(percentText, stageText) {
      if (pct.textContent !== percentText) {
        pct.textContent = percentText;
      }
      if (now.textContent !== stageText) {
        now.textContent = stageText;
      }
    }

    return {
      anim: anim,
      arc: arc,
      circumference: circumference,
      setProgress: setProgress,
      setReadout: setReadout
    };
  }

  global.LOAD_STAGES = LOAD_STAGES;
  global.RingLoader = { create: create, spec: RING };
})(window);
"""


def synthesize():
    """返回 (rows, stages, total_ms)。rows 是 CSV 的数据行，stages 带中位时长与累计区间。"""
    rng = random.Random(SEED)
    rows = []
    stages = []
    start = 0
    for stage, label, lo, hi in STAGE_SPECS:
        samples = [rng.randrange(lo // STEP_MS, hi // STEP_MS + 1) * STEP_MS for _ in range(ATTEMPTS)]
        for attempt, ms in enumerate(samples, start=1):
            rows.append({"stage": stage, "label": label, "attempt": attempt, "ms": ms})
        median = sorted(samples)[len(samples) // 2]
        stages.append({
            "stage": stage,
            "label": label,
            "medianMs": median,
            "samplesMs": samples,
            "startMs": start,
            "endMs": start + median,
        })
        start += median
    return rows, stages, start


def render_csv(rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=["stage", "label", "attempt", "ms"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def render_js(stages, total_ms):
    ranges = {stage: [lo, hi] for stage, _label, lo, hi in STAGE_SPECS}
    stage_lines = []
    for s in stages:
        samples = ", ".join(str(v) for v in s["samplesMs"])
        stage_lines.append(
            "      {{ stage: '{stage}', label: '{label}', medianMs: {median}, "
            "samplesMs: [{samples}], startMs: {start}, endMs: {end} }}".format(
                stage=s["stage"], label=s["label"], median=s["medianMs"],
                samples=samples, start=s["startMs"], end=s["endMs"],
            )
        )
    stages_block = "[\n" + ",\n".join(stage_lines) + "\n    ]"
    text = RING_JS_TEMPLATE
    text = text.replace("__SEED__", str(SEED))
    text = text.replace("__RANGES__", json.dumps(ranges, ensure_ascii=False, separators=(", ", ": ")))
    text = text.replace("__STAGES__", stages_block)
    text = text.replace("__TOTAL__", str(total_ms))
    return text


def main():
    parser = argparse.ArgumentParser(description="合成阶段耗时 CSV 与 ringloader.js")
    default_root = Path(__file__).resolve().parents[1]
    parser.add_argument("--out", type=Path, default=default_root, help="输出根目录，默认 task/")
    parser.add_argument("--check", action="store_true", help="只打印，不写文件")
    args = parser.parse_args()

    rows, stages, total_ms = synthesize()
    csv_text = render_csv(rows)
    js_text = render_js(stages, total_ms)

    if args.check:
        print(csv_text, end="")
        print("--- ringloader.js ---")
        print(js_text, end="")
        return

    out_root = args.out.resolve()
    for rel, text in ((CSV_REL, csv_text), (JS_REL, js_text)):
        target = out_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        print("写出", rel)


if __name__ == "__main__":
    main()
