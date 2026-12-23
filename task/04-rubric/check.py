#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""判定脚本：逐条核对 rubric.md 的 10 条判据与 5 条交付结构断言。

用法（在 task/ 目录下，或任意目录；路径一律以本文件位置为基准）：
    python 04-rubric/check.py
    python task/04-rubric/check.py

依赖：Python 3 标准库 + Playwright（含 Chromium）。
      pip install playwright
      playwright install chromium
      缺 Playwright 时打印上面两条安装命令并以非零码退出，不跳过页面类判据。
输出：每条一行  PASS|FAIL  判据编号  判据名  实测值
      页面类判据在 file:// 与 http:// 两种打开方式下各跑一遍，编号带 [file] / [http] 后缀。
      任一条失败时退出码为 1。
"""

import csv
import math
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
REF = TASK / "03-reference"
BRIEF = TASK / "01-brief" / "需求原文.md"
RUBRIC = HERE / "rubric.md"
LICENSE = TASK / "05-licenses" / "来源与授权.md"
CSV_PATH = TASK / "02-inputs" / "load_stages.csv"
REF_SVG = TASK / "02-inputs" / "参考图-终态.svg"
SEED_SCRIPT = TASK / "tools" / "seedstages.py"

REQUIRED_DIRS = ["01-brief", "02-inputs", "03-reference", "04-rubric"]
# 文件卫生：task/ 里出现这些目录或扩展名就判失败；清单外的其它文件只计数
FORBIDDEN_DIRS = {"__pycache__", "node_modules"}
FORBIDDEN_EXT = {".pyc", ".pyo", ".tmp", ".bak", ".log", ".woff", ".woff2", ".ttf", ".otf", ".eot"}
RASTER_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".avif"}
REQUIRED_FILES = [
    "01-brief/需求原文.md",
    "02-inputs/load_stages.csv",
    "02-inputs/参考图-终态.svg",
    "03-reference/index.html",
    "03-reference/assets/style.css",
    "03-reference/src/ringloader.js",
    "03-reference/src/stagebar.js",
    "03-reference/src/pauseframe.js",
    "03-reference/README.md",
    "04-rubric/rubric.md",
    "04-rubric/check.py",
    "05-licenses/来源与授权.md",
    "tools/seedstages.py",
]
STAGE_NAMES = ["connect", "auth", "fetch", "render"]

# —— 规范取值：一律从 01-brief/需求原文.md 的 R1、R2 解析，本文件不另写一份 ——
RING_START_DEG = -90.0
RING_SWEEP_DEG = 720.0
SCENE = "加载动画"
KIND = "Visual Coding SVG 与动画"
LEVEL = "中等"
SAMPLE_LICENSE = "本单样本许可"
LICENSE_STATEMENT = ("上述自拟、自绘、自写的素材与代码按「本单样本许可」授权：授权委托方用于 AI 模型训练与评测，允许改写加工；"
                     "样本仅供委托方评测与训练，不转售，不向第三方再分发。")
SOURCES = ("脚本合成", "自绘", "自写")


def parse_spec():
    """从需求原文解析规范取值；解析不到就抛错。"""
    text = BRIEF.read_text(encoding="utf-8")

    def num(pattern):
        m = re.search(pattern, text)
        if not m:
            raise ValueError(f"需求原文里找不到 {pattern}")
        return float(m.group(1))

    def color(pattern):
        m = re.search(pattern, text)
        if not m:
            raise ValueError(f"需求原文里找不到 {pattern}")
        return m.group(1).upper()

    glow = re.search(r"在\s*([\d.]+)–([\d.]+)\s*之间呼吸", text)
    gradient = re.search(r"渐变（`(#[0-9A-Fa-f]{6})`\s*→\s*`(#[0-9A-Fa-f]{6})`）", text)
    if not glow or not gradient:
        raise ValueError("需求原文里找不到辉光范围或描边渐变")
    return {
        "radius": num(r"同半径\s*(\d+)"),
        "stroke": num(r"同线宽\s*(\d+)"),
        "track_color": color(r"轨道颜色\s*`(#[0-9A-Fa-f]{6})`"),
        "ground": color(r"底色\s*`(#[0-9A-Fa-f]{6})`"),
        "track_contrast": num(r"对比度不低于\s*([\d.]+):1"),
        "gradient": [gradient.group(1).upper(), gradient.group(2).upper()],
        "glow_blur": num(r"高斯模糊\s*(\d+)"),
        "glow_range": [float(glow.group(1)), float(glow.group(2))],
        "tick_count": int(num(r"环外\s*(\d+)\s*道刻度")),
        "tick_inner": num(r"内缘半径\s*(\d+)"),
        "tick_minor": num(r"短刻度外缘\s*(\d+)"),
        "tick_major": num(r"长刻度外缘\s*(\d+)"),
        "tick_every": int(num(r"每\s*(\d+)\s*道一道长刻度")),
        "tick_minor_color": color(r"短刻度\s*`(#[0-9A-Fa-f]{6})`"),
        "tick_major_color": color(r"长刻度\s*`(#[0-9A-Fa-f]{6})`"),
        "tick_major_contrast": num(r"长刻度对底色的对比度不低于\s*([\d.]+):1"),
        "bar_width": num(r"条宽之和\s*(\d+)"),
        "bar_height": num(r"条高\s*(\d+)"),
        "bar_radius": num(r"圆角\s*(\d+)"),
        "bar_gap": num(r"段间留缝\s*(\d+)"),
        "accent": color(r"填充色是强调色\s*`(#[0-9A-Fa-f]{6})`"),
        "pct_font": num(r"字号\s*(\d+)px"),
        "strip_gap": num(r"间距不小于\s*(\d+)"),
    }


try:
    SPEC = parse_spec()
    SPEC_ERROR = ""
except Exception as exc:  # noqa: BLE001 - 需求原文缺失或被改坏时，判据会带着原因记 FAIL
    SPEC = None
    SPEC_ERROR = f"{type(exc).__name__}: {exc}"


def spec():
    if SPEC is None:
        raise ValueError("需求原文的规范值解析失败：" + SPEC_ERROR)
    return SPEC


RING_RADIUS = SPEC["radius"] if SPEC else float("nan")
RING_STROKE = SPEC["stroke"] if SPEC else float("nan")
BAR_WIDTH = SPEC["bar_width"] if SPEC else float("nan")
BAR_HEIGHT = SPEC["bar_height"] if SPEC else float("nan")
BAR_GAP = SPEC["bar_gap"] if SPEC else float("nan")
PCT_FONT_PX = SPEC["pct_font"] if SPEC else float("nan")

NAMES = {
    "S1": "目录与清单文件齐全",
    "S2": "R1–R6 与 rubric 双向覆盖",
    "S3": "来源与授权逐文件条目",
    "S4": "选题段与页面标题一致",
    "S5": "seedstages.py 生成物可复现",
    "V1": "环形与阶段条同屏且无横向滚动",
    "V2": "计算样式与规范取值一致",
    "V3": "提示框排版",
    "F1": "环形描边与朝向随进度变化",
    "F2": "阶段条逐段填满",
    "F3": "暂停冻结、续播接着走、播完归位",
    "F4": "悬停与键盘聚焦提示",
    "Q1": "已填宽度与中位时长占比一致",
    "Q2": "百分比与累计中位时长一致",
    "Q3": "启动说明与页面自包含计数",
}

RESULTS = []

RAF_COUNTER_JS = """
(() => {
  const original = window.requestAnimationFrame.bind(window);
  window.__rafCalls = 0;
  window.requestAnimationFrame = function (callback) {
    window.__rafCalls += 1;
    return original(callback);
  };
})();
"""

SNAPSHOT_JS = """
() => {
  const byId = (id) => document.getElementById(id);
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { x: r.left, y: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height };
  };
  const arc = byId('ring-arc');
  const glow = byId('ring-glow');
  const track = byId('ring-track');
  const cs = getComputedStyle(arc);
  const m = new DOMMatrixReadOnly(cs.transform);
  const names = ['connect', 'auth', 'fetch', 'render'];
  const anims = document.getAnimations();
  return {
    times: anims.map((a) => a.currentTime),
    plays: anims.map((a) => a.playState),
    dash: cs.strokeDasharray.split(/[ ,]+/).map(parseFloat),
    angle: Math.atan2(m.b, m.a) * 180 / Math.PI,
    arcOpacity: parseFloat(cs.opacity),
    glowOpacity: parseFloat(getComputedStyle(glow).opacity),
    glowVisibility: getComputedStyle(glow).visibility,
    pct: byId('pct').textContent,
    now: byId('stage-now').textContent,
    elapsed: byId('elapsed').textContent,
    state: byId('stage').getAttribute('data-state'),
    status: byId('status').textContent,
    playDisabled: byId('btn-play').disabled,
    pauseDisabled: byId('btn-pause').disabled,
    rafCalls: window.__rafCalls === undefined ? null : window.__rafCalls,
    active: document.activeElement ? document.activeElement.id : '',
    fills: names.map((s) => {
      const el = byId('fill-' + s);
      return { stage: s, css: parseFloat(getComputedStyle(el).width), box: box(el) };
    }),
    tracks: names.map((s) => {
      const el = byId('track-' + s);
      const st = getComputedStyle(el);
      return { stage: s, css: parseFloat(st.width), height: parseFloat(st.height), box: box(el) };
    }),
    ring: box(track),
    ringR: parseFloat(arc.getAttribute('r')),
    ringStroke: parseFloat(getComputedStyle(track).strokeWidth),
    ticks: box(byId('ring-ticks')),
    head: box(byId('bar-head')),
    strips: Array.from(byId('stagebar').querySelectorAll('.seg-strip')).map((g) => (
      Array.from(g.querySelectorAll('circle')).map((c) => ({
        box: box(c),
        fill: getComputedStyle(c).fill,
        median: c.classList.contains('is-median')
      }))
    )),
    pctBox: box(byId('pct')),
    nowBox: box(byId('stage-now')),
    controls: box(document.querySelector('.controls')),
    tip: { hidden: byId('tip').hidden, text: byId('tip').innerText, box: box(byId('tip')) },
    view: {
      scrollW: document.documentElement.scrollWidth,
      clientW: document.documentElement.clientWidth,
      innerW: window.innerWidth,
      innerH: window.innerHeight
    }
  };
}
"""

STATIC_JS = """
() => {
  const byId = (id) => document.getElementById(id);
  const cs = (el) => getComputedStyle(el);
  const names = ['connect', 'auth', 'fetch', 'render'];
  const arc = byId('ring-arc');
  const track = byId('ring-track');
  return {
    title: document.title,
    h1: document.querySelector('h1').textContent,
    canvasLike: document.querySelectorAll('canvas, img, image').length,
    arc: { strokeWidth: cs(arc).strokeWidth, linecap: cs(arc).strokeLinecap, fill: cs(arc).fill, r: arc.getAttribute('r') },
    track: { strokeWidth: cs(track).strokeWidth, fill: cs(track).fill, r: track.getAttribute('r') },
    arcStroke: cs(arc).stroke,
    arcStops: [byId('arc-stop-from').getAttribute('stop-color'), byId('arc-stop-to').getAttribute('stop-color')],
    ticks: byId('ring-ticks').children.length,
    tickLines: Array.from(byId('ring-ticks').children).map((l) => ({
      major: l.classList.contains('is-major'),
      y1: parseFloat(l.getAttribute('y1')),
      y2: parseFloat(l.getAttribute('y2'))
    })),
    trackStroke: cs(track).stroke,
    minorTickStroke: cs(byId('ring-ticks').children[1]).stroke,
    majorTickStroke: cs(byId('ring-ticks').children[0]).stroke,
    ground: cs(document.body).backgroundColor,
    ink: cs(byId('pct')).fill,
    rx: names.map((s) => cs(byId('track-' + s)).rx),
    glowBlur: parseFloat(byId('arc-glow').querySelector('feGaussianBlur').getAttribute('stdDeviation')),
    glowKeyframes: (() => {
      const a = byId('ring-glow').getAnimations().find((x) => x.effect.getKeyframes().some((k) => k.opacity !== undefined));
      if (!a) { return null; }
      const v = a.effect.getKeyframes().map((k) => parseFloat(k.opacity));
      return [Math.min.apply(null, v), Math.max.apply(null, v)];
    })(),
    headExists: !!byId('bar-head'),
    pctFontSize: cs(byId('pct')).fontSize,
    fontFamily: cs(document.body).fontFamily,
    fillColors: names.map((s) => cs(byId('fill-' + s)).fill),
    labels: names.map((s) => byId('seg-' + s).querySelector('.seg-name').textContent),
    msLabels: names.map((s) => byId('seg-' + s).querySelector('.seg-ms').textContent),
    pageData: window.LOAD_STAGES ? window.LOAD_STAGES.stages.map((s) => s.medianMs) : null
  };
}
"""


# ———————————————————— 基础工具 ————————————————————

def record(ok, cid, name, measured):
    RESULTS.append((bool(ok), cid, name, str(measured)))
    print(f"{'PASS' if ok else 'FAIL'}  {cid}  {name}  {measured}", flush=True)


def run(cid, name, fn, *args):
    """跑一条判据；抛异常按 FAIL 记，不让后面的判据跟着崩。"""
    try:
        ok, measured = fn(*args)
    except Exception as exc:  # noqa: BLE001 - 任何异常都算这条判据不达标
        record(False, cid, name, f"异常：{type(exc).__name__}: {exc}")
        return
    record(ok, cid, name, measured)


def read_text(path):
    return path.read_text(encoding="utf-8")


def js_round(value):
    return math.floor(value + 0.5)


def ang_diff(a, b):
    return abs(((a - b + 180.0) % 360.0) - 180.0)


def hits(a, b):
    return a["x"] < b["r"] and b["x"] < a["r"] and a["y"] < b["b"] and b["y"] < a["b"]


def inside(inner, outer, eps=0.5):
    return (inner["x"] >= outer["x"] - eps and inner["r"] <= outer["r"] + eps
            and inner["y"] >= outer["y"] - eps and inner["b"] <= outer["b"] + eps)


def union(boxes):
    return {
        "x": min(b["x"] for b in boxes),
        "y": min(b["y"] for b in boxes),
        "r": max(b["r"] for b in boxes),
        "b": max(b["b"] for b in boxes),
    }


def box_str(b):
    return f"({b['x']:.0f},{b['y']:.0f})-({b['r']:.0f},{b['b']:.0f})"


def parse_rgb(text):
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", text.strip())
    if not m:
        return None
    return tuple(int(g) for g in m.groups())


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def contrast_ratio(fg, bg):
    """两种 sRGB 颜色的对比度（WCAG 公式）。"""
    def lum(rgb):
        parts = []
        for c in rgb:
            v = c / 255
            parts.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    a, b = lum(fg), lum(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def load_stages():
    """从 CSV 独立算出各阶段中位数与累计区间，不读页面里的数据。"""
    with open(CSV_PATH, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        header = list(reader.fieldnames or [])
        rows = list(reader)
    grouped = {}
    for row in rows:
        grouped.setdefault(row["stage"], []).append(row)
    stages = []
    start = 0
    for key, group in grouped.items():
        samples = sorted(int(r["ms"]) for r in group)
        median = samples[len(samples) // 2]
        stages.append({
            "stage": key,
            "label": group[0]["label"],
            "samples": samples,
            "raw": [int(r["ms"]) for r in group],
            "median": median,
            "start": start,
            "end": start + median,
        })
        start += median
    return header, rows, stages, start


# ———————————————————— 交付结构断言 ————————————————————

def scan_hygiene():
    """扫一遍 task/：返回 (违规路径, 清单外文件, 清单内的位图)。

    只拦缓存、临时文件、字体文件与 node_modules；清单外的其它文件（委托方另存的截图、笔记等）
    只计数，不算违规。位图只查交付清单里的文件。
    """
    dirty = []
    extras = []
    for path in sorted(TASK.rglob("*")):
        rel = path.relative_to(TASK).as_posix()
        parts = path.relative_to(TASK).parts
        if path.is_dir():
            if path.name in FORBIDDEN_DIRS:
                dirty.append(rel + "/")
            continue
        if not path.is_file():
            continue
        if any(part in FORBIDDEN_DIRS for part in parts):
            continue  # 所在目录已经记为违规
        if path.suffix.lower() in FORBIDDEN_EXT:
            dirty.append(rel)
        if rel not in REQUIRED_FILES:
            extras.append(rel)
    manifest_raster = [f for f in REQUIRED_FILES if Path(f).suffix.lower() in RASTER_EXT]
    return dirty, extras, manifest_raster


def check_s1():
    missing_dirs = [d for d in REQUIRED_DIRS if not (TASK / d).is_dir()]
    missing_files = [f for f in REQUIRED_FILES if not (TASK / f).is_file()]
    header, rows, stages, total = load_stages()
    csv_ok = (header == ["stage", "label", "attempt", "ms"] and len(rows) == 12
              and [s["stage"] for s in stages] == STAGE_NAMES
              and all(sorted(int(r["attempt"]) for r in rows if r["stage"] == s) == [1, 2, 3] for s in STAGE_NAMES))
    root = ElementTree.parse(REF_SVG).getroot()
    circles = [e for e in root.iter() if e.tag.endswith("circle")]
    segs = [e for e in root.iter() if e.tag.endswith("rect") and e.get("class") == "seg"]
    svg_ok = len(circles) >= 2 and len(segs) == 4
    dirty, extras, manifest_raster = scan_hygiene()
    ok = not missing_dirs and not missing_files and csv_ok and svg_ok and not dirty and not manifest_raster
    measured = (f"缺目录={missing_dirs or '无'}；缺文件={missing_files or '无'}；"
                f"CSV={'12 行/4 阶段×3 次' if csv_ok else '不符合'}，中位数={[s['median'] for s in stages]}，总时长={total} ms；"
                f"参考图 circle={len(circles)}、seg={len(segs)}；"
                f"文件卫生违规={dirty or '无'}；清单内位图={manifest_raster or '无'}；清单外文件 {len(extras)} 个（不判失败）")
    return ok, measured


def check_s3():
    text = read_text(LICENSE)
    lines = text.splitlines()
    # 只核对交付清单里 02-inputs/ 与 03-reference/ 下的文件；清单外另存的文件不要求有条目
    rels = [f for f in REQUIRED_FILES
            if f.startswith(("02-inputs/", "03-reference/")) and (TASK / f).is_file()]
    missing = [r for r in rels if r not in text]
    unlicensed = [r for r in rels if r not in missing
                  and not any(r in line and SAMPLE_LICENSE in line and any(s in line for s in SOURCES) for line in lines)]
    extra = ["01-brief/需求原文.md", "04-rubric/rubric.md", "04-rubric/check.py", "tools/seedstages.py"]
    extra_bad = [r for r in extra if not any(r in line and SAMPLE_LICENSE in line for line in lines)]
    seed = "20261223" in text
    bounds = ["480", "800", "700", "1100", "1700", "2400", "1200", "1800"]
    ranges_ok = all(b in text for b in bounds)
    statement_ok = LICENSE_STATEMENT in text
    words_ok = all(k in text for k in ("训练", "评测", "改写加工", "不转售"))
    no_cc = "cc by 4.0" not in text.lower()
    # 「再分发」只许出现在「不向第三方再分发」这个否定短语里
    redistribution_ok = text.count("再分发") == text.count("不向第三方再分发") and "允许再分发" not in text
    ok = (not missing and not unlicensed and not extra_bad and seed and ranges_ok
          and statement_ok and words_ok and no_cc and redistribution_ok)
    measured = (f"文件={len(rels)}，缺条目={missing or '无'}；种子={'有' if seed else '无'}；"
                f"条目未写来源与「{SAMPLE_LICENSE}」={unlicensed or '无'}；取值范围={'齐' if ranges_ok else '缺'}；"
                f"其余自造文件 {len(extra) - len(extra_bad)}/{len(extra)} 写明「{SAMPLE_LICENSE}」；"
                f"文末授权声明={'逐字一致' if statement_ok else '缺或不一致'}；"
                f"训练/评测/改写加工/不转售={'齐' if words_ok else '缺'}；"
                f"含 CC BY 4.0={'是' if not no_cc else '否'}；"
                f"再分发只出现在否定短语里={'是' if redistribution_ok else '否'}")
    return ok, measured


def check_s5():
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run([sys.executable, str(SEED_SCRIPT), "--out", tmp],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            return False, f"seedstages.py 退出码 {proc.returncode}：{(proc.stderr or '').strip()[:200]}"
        pairs = [
            (CSV_PATH, Path(tmp) / "02-inputs" / "load_stages.csv"),
            (REF / "src" / "ringloader.js", Path(tmp) / "03-reference" / "src" / "ringloader.js"),
        ]
        same = [a.read_bytes() == b.read_bytes() if b.is_file() else False for a, b in pairs]
    ok = all(same)
    measured = f"CSV 逐字节一致={same[0]}；ringloader.js 逐字节一致={same[1]}"
    return ok, measured


def parse_rubric():
    """返回 (组名 -> 条目编号列表, 条目编号 -> {name, group, fields})。"""
    groups = {}
    items = {}
    current = None
    group = None
    for line in read_text(RUBRIC).splitlines():
        g = re.match(r"^##\s*(视觉|功能|定量)", line)
        if g:
            group = g.group(1)
            groups.setdefault(group, [])
            continue
        m = re.match(r"^###\s*([VFQ]\d+)\s+(.+?)\s*$", line)
        if m:
            current = {"name": m.group(2), "group": group, "fields": {}}
            items[m.group(1)] = current
            groups.setdefault(group, []).append(m.group(1))
            continue
        f = re.match(r"^-\s*(判定方法|达标条件|对应断言|对应需求)：(.*)$", line)
        if f and current is not None:
            current["fields"][f.group(1)] = f.group(2).strip()
    return groups, items


def parse_rubric_spec():
    """从 rubric.md 的 V2 达标条件里解析规范取值，键名与 parse_spec() 对应。"""
    _groups, items = parse_rubric()
    line = items["V2"]["fields"]["达标条件"]

    def num(pattern):
        m = re.search(pattern, line)
        if not m:
            raise ValueError(f"V2 达标条件里找不到 {pattern}")
        return float(m.group(1))

    def color(pattern):
        m = re.search(pattern, line)
        if not m:
            raise ValueError(f"V2 达标条件里找不到 {pattern}")
        return m.group(1).upper()

    contrasts = [float(x) for x in re.findall(r"对比度不低于\s*([\d.]+):1", line)]
    stops = re.search(r"色标为\s*(#[0-9A-Fa-f]{6})\s*与\s*(#[0-9A-Fa-f]{6})", line)
    if len(contrasts) < 2 or not stops:
        raise ValueError("V2 达标条件里找不到对比度或渐变色标")
    return {
        "radius": num(r"线宽\s*\d+px、圆头线帽、无填充、半径\s*(\d+)"),
        "stroke": num(r"线宽\s*(\d+)px"),
        "track_color": color(r"轨道颜色\s*(#[0-9A-Fa-f]{6})"),
        "track_contrast": contrasts[0],
        "gradient": [stops.group(1).upper(), stops.group(2).upper()],
        "glow_blur": num(r"高斯模糊\s*(\d+)"),
        "tick_count": num(r"环外\s*(\d+)\s*道刻度"),
        "tick_inner": num(r"内缘半径\s*(\d+)"),
        "tick_minor": num(r"短刻度外缘\s*(\d+)"),
        "tick_major": num(r"长刻度外缘\s*(\d+)"),
        "tick_every": num(r"每\s*(\d+)\s*道一道长刻度"),
        "tick_major_color": color(r"长刻度颜色\s*(#[0-9A-Fa-f]{6})"),
        "tick_major_contrast": contrasts[1],
        "bar_height": num(r"每段高\s*(\d+)px"),
        "bar_radius": num(r"圆角\s*(\d+)px"),
        "bar_width": num(r"条宽之和\s*(\d+)"),
        "bar_gap": num(r"留缝\s*(\d+)px"),
        "pct_font": num(r"字号\s*(\d+)px"),
        "accent": color(r"强调色\s*(#[0-9A-Fa-f]{6})"),
        "strip_gap": num(r"间距不小于\s*(\d+)px"),
    }


def check_s2():
    brief = read_text(BRIEF)
    brief_rs = sorted(set(re.findall(r"^###\s*R(\d+)\s", brief, re.M)), key=int)
    groups, items = parse_rubric()
    counts = {g: len(groups.get(g, [])) for g in ("视觉", "功能", "定量")}
    problems = []
    if brief_rs != ["1", "2", "3", "4", "5", "6"]:
        problems.append(f"需求原文定义的 R 编号={brief_rs}")
    if counts != {"视觉": 3, "功能": 4, "定量": 3}:
        problems.append(f"rubric 条数={counts}")
    covered = set()
    executed = {r[1].split("[")[0] for r in RESULTS}
    for cid, item in items.items():
        fields = item["fields"]
        empty = [k for k in ("判定方法", "达标条件", "对应断言", "对应需求") if not fields.get(k)]
        if empty:
            problems.append(f"{cid} 缺字段 {empty}")
            continue
        refs = re.findall(r"R(\d+)", fields["对应需求"])
        asserts = re.findall(r"\b([A-Z]\d+)\b", fields["对应断言"])
        if not refs:
            problems.append(f"{cid} 没写需求编号")
        if not asserts:
            problems.append(f"{cid} 没写断言编号")
        for r in refs:
            if r not in brief_rs:
                problems.append(f"{cid} 引用了未定义的 R{r}")
            covered.add(r)
        for a in asserts:
            if a not in NAMES:
                problems.append(f"{cid} 引用了不存在的断言 {a}")
            elif a not in executed:
                problems.append(f"{cid} 引用的断言 {a} 没有执行结果")
        if cid not in asserts:
            problems.append(f"{cid} 的对应断言里没有 {cid} 自身")
    uncovered = sorted(set(brief_rs) - covered, key=int)
    if uncovered:
        problems.append(f"rubric 没有覆盖 R{uncovered}")
    # 规范取值三方比对里的「rubric」一端：rubric V2 写的值必须与需求原文解析出的值一致
    spec_bad = []
    rubric_spec = None
    if SPEC is None:
        spec_bad.append("需求原文规范值解析失败：" + SPEC_ERROR)
    else:
        try:
            rubric_spec = parse_rubric_spec()
        except Exception as exc:  # noqa: BLE001
            rubric_spec = None
            spec_bad.append(f"rubric V2 规范值解析失败：{type(exc).__name__}: {exc}")
        if rubric_spec:
            for key, value in rubric_spec.items():
                if value != SPEC[key]:
                    spec_bad.append(f"{key}: rubric={value} 需求原文={SPEC[key]}")
    if spec_bad:
        problems.append("规范值不一致：" + "；".join(spec_bad))
    ok = not problems
    measured = (f"需求 R{brief_rs}；rubric 视觉 {counts['视觉']} 功能 {counts['功能']} 定量 {counts['定量']}，共 {len(items)} 条；"
                f"未覆盖需求={['R' + r for r in uncovered] or '无'}；"
                f"规范值 rubric 对需求原文={len(rubric_spec or {})} 项，不一致={spec_bad or '无'}；问题={problems or '无'}")
    return ok, measured


def parse_topic():
    brief = read_text(BRIEF)
    m = re.search(r"^##\s*选题\s*$(.*?)(?=^##\s)", brief, re.M | re.S)
    section = m.group(1) if m else ""

    def field(name):
        fm = re.search(name + r"\s*=\s*([^；。\n]+)", section)
        return fm.group(1).strip() if fm else None

    return field("场景"), field("题型"), field("难度")


def check_s4(static):
    scene, kind, level = parse_topic()
    expected = scene == SCENE and kind == KIND and level == LEVEL
    title = static["title"]
    in_title = all(v is not None and v in title for v in (scene, kind, level))
    ok = expected and in_title
    measured = (f"选题段 场景={scene} 题型={kind} 难度={level}；页面标题={title!r}；"
                f"三项都在标题里={in_title}")
    return ok, measured


# ———————————————————— 页面判据 ————————————————————

def bar_scale(snap):
    """SVG 用户单位 → 渲染像素的比例，用四段轨道的渲染宽度之和除以需求原文里的条宽之和。"""
    rendered = sum(t["box"]["w"] for t in snap["tracks"])
    return rendered / BAR_WIDTH


def ring_geometry(snap):
    """环形圆心、内圈半径与外框全部从 DOM 量出来。

    圆心取轨道圆的包围盒中心（描边带虚线，包围盒会随进度变，不能用）；
    内圈半径 = 轨道半径减半个线宽，按轨道包围盒量出的缩放换算；
    外框取刻度组的包围盒（刻度改长改短，外框跟着变）。
    """
    track = snap["ring"]
    cx = (track["x"] + track["r"]) / 2
    cy = (track["y"] + track["b"]) / 2
    scale = track["w"] / (2 * snap["ringR"])
    inner = (snap["ringR"] - snap["ringStroke"] / 2) * scale
    return cx, cy, inner, snap["ticks"]


def seek(page, ms):
    page.evaluate("ms => window.LoadPage.seek(ms)", ms)
    page.wait_for_timeout(50)
    return page.evaluate(SNAPSHOT_JS)


def wait_finished(page):
    """等全部动画都自然播完，再留一点时间让页面把状态归位。"""
    page.wait_for_function(
        "() => document.getAnimations().length >= 5 && document.getAnimations().every((a) => a.playState === 'finished')",
        timeout=30000)
    page.wait_for_timeout(200)


def is_done(snap):
    """播完后的归位状态：已完成、播放按钮可用、暂停按钮不可用、读数 100%。"""
    return (snap["state"] == "finished" and snap["status"] == "已完成"
            and not snap["playDisabled"] and snap["pauseDisabled"] and snap["pct"] == "100%"
            and all(p == "finished" for p in snap["plays"]))


def is_fresh_start(snap, total):
    """刚点完播放或重播：全部动画都在跑，时间从 0 起算，读数与该时刻一致。"""
    t = min(snap["times"])
    return (all(p == "running" for p in snap["plays"]) and snap["state"] == "playing"
            and 50.0 <= t <= 1200.0 and snap["pct"] != "100%"
            and abs(snap["dash"][0] - t / total * 2 * math.pi * RING_RADIUS) <= 4.0)


def tip_matches(stage, snap):
    """提示框可见，三行文本：阶段名；中位耗时 N ms；三次采样 a / b / c ms（按 CSV 里的采样顺序）。"""
    text = re.sub(r"\s+", "", snap["tip"]["text"])
    want_median = f"中位耗时{stage['median']}ms"
    want_samples = "三次采样" + "/".join(str(v) for v in stage["raw"]) + "ms"
    return not snap["tip"]["hidden"] and stage["label"] in text and want_median in text and want_samples in text


def measure_v1(snap):
    """量一次布局，返回 (是否达标, 实测文字, 横向滚动宽度/视口宽)。"""
    cx, cy, inner, ring_box = ring_geometry(snap)
    bar = union([t["box"] for t in snap["tracks"]])
    ctl = snap["controls"]
    view = snap["view"]
    viewport = {"x": 0, "y": 0, "r": view["innerW"], "b": view["innerH"]}
    readout = union([snap["pctBox"], snap["nowBox"]])
    corners = [(readout["x"], readout["y"]), (readout["r"], readout["y"]),
               (readout["x"], readout["b"]), (readout["r"], readout["b"])]
    far = max(math.hypot(x - cx, y - cy) for x, y in corners)
    no_h_scroll = view["scrollW"] <= view["clientW"]
    on_screen = inside(ring_box, viewport) and inside(bar, viewport) and inside(ctl, viewport)
    disjoint = not hits(ring_box, bar) and not hits(ring_box, ctl) and not hits(bar, ctl)
    in_ring = far <= inner
    ok = no_h_scroll and on_screen and disjoint and in_ring
    measured = (f"环形（刻度包围盒）{box_str(ring_box)}、阶段条{box_str(bar)}、控件区{box_str(ctl)} 都在视口内={on_screen}，"
                f"两两不相交={disjoint}，读数最远角距圆心 {far:.1f}px ≤ 内圈半径 {inner:.1f}px={in_ring}")
    return ok, measured, f"{view['scrollW']}/{view['clientW']}"


def check_v1(page, total):
    # 加载时量一次，再固定到终态（读数最宽的「100%」加「加载完成」）量一次
    rows = []
    ok = True
    scroll = ""
    for label, snap in (("加载时", page.evaluate(SNAPSHOT_JS)), ("终态", seek(page, total))):
        part_ok, part, scroll = measure_v1(snap)
        ok = ok and part_ok
        rows.append(f"{label}（读数 {snap['pct']}）：{part}")
    return ok, f"scrollWidth={scroll}；" + "；".join(rows)


def check_v2(page, static):
    """规范取值三方比对里的「页面实测」一端：实测值对需求原文解析出的规范值。"""
    s = spec()
    css = re.sub(r"/\*.*?\*/", "", read_text(REF / "assets" / "style.css"), flags=re.S)
    snap = page.evaluate(SNAPSHOT_JS)
    scale = bar_scale(snap)
    arc = static["arc"]
    track = static["track"]
    stroke_px = f"{s['stroke']:.0f}px"
    radius = f"{s['radius']:.0f}"
    ring_ok = (arc["strokeWidth"] == stroke_px and arc["linecap"] == "round" and arc["fill"] == "none"
               and track["strokeWidth"] == stroke_px and track["fill"] == "none"
               and arc["r"] == radius and track["r"] == radius
               and static["arcStroke"].replace('"', "") == "url(#arc-grad)"
               and [c.upper() for c in static["arcStops"]] == s["gradient"])
    ground = parse_rgb(static["ground"])
    track_rgb = parse_rgb(static["trackStroke"])
    minor_rgb = parse_rgb(static["minorTickStroke"])
    major_rgb = parse_rgb(static["majorTickStroke"])
    track_contrast = contrast_ratio(track_rgb, ground)
    major_contrast = contrast_ratio(major_rgb, ground)
    track_ok = track_rgb == hex_to_rgb(s["track_color"]) and track_contrast >= s["track_contrast"]
    ticks = static["tickLines"]
    major_idx = [i for i, t in enumerate(ticks) if t["major"]]
    tick_ok = (len(ticks) == s["tick_count"] and major_idx == list(range(0, s["tick_count"], s["tick_every"]))
               and all(t["y1"] == -s["tick_inner"] for t in ticks)
               and all(t["y2"] == -s["tick_minor"] for t in ticks if not t["major"])
               and all(t["y2"] == -s["tick_major"] for t in ticks if t["major"])
               and minor_rgb == hex_to_rgb(s["tick_minor_color"])
               and major_rgb == hex_to_rgb(s["tick_major_color"]) and major_contrast >= s["tick_major_contrast"])
    lo, hi = s["glow_range"]
    kf = static["glowKeyframes"]
    glow_ok = static["glowBlur"] == s["glow_blur"] and kf is not None and kf[0] >= lo - 1e-6 and kf[1] <= hi + 1e-6
    widths = [t["css"] for t in snap["tracks"]]
    heights = [t["height"] for t in snap["tracks"]]
    gaps = [round(snap["tracks"][i + 1]["box"]["x"] - snap["tracks"][i]["box"]["r"], 3) for i in range(3)]
    radius_px = f"{s['bar_radius']:.0f}px"
    bar_ok = (abs(sum(widths) - s["bar_width"]) <= 0.01 and all(abs(h - s["bar_height"]) <= 0.01 for h in heights)
              and all(abs(g / scale - s["bar_gap"]) <= 0.01 for g in gaps)
              and all(r == radius_px for r in static["rx"]))
    font_ok = static["pctFontSize"] == f"{s['pct_font']:.0f}px"
    colors = [parse_rgb(c) for c in static["fillColors"]]
    color_ok = colors == [hex_to_rgb(s["accent"])] * 4
    head_ok = static["headExists"]
    ink = parse_rgb(static["ink"])
    strip_bad = []
    min_gap = None
    for stage_name, dots in zip(STAGE_NAMES, snap["strips"]):
        if len(dots) != 3 or sum(1 for d in dots if d["median"]) != 1:
            strip_bad.append(f"{stage_name} 点数或中位数个数不对")
            continue
        for d in dots:
            want = ink if d["median"] else ground
            if parse_rgb(d["fill"]) != want:
                strip_bad.append(f"{stage_name} {'中位数' if d['median'] else '采样'}点填充不对")
        centers = sorted((d["box"]["x"] + d["box"]["r"]) / 2 for d in dots)
        for a, b in zip(centers, centers[1:]):
            gap = (b - a) / scale
            min_gap = gap if min_gap is None else min(min_gap, gap)
            if gap < s["strip_gap"] - 0.01:
                strip_bad.append(f"{stage_name} 点距 {gap:.2f} 小于 {s['strip_gap']}")
    strip_ok = not strip_bad
    family = static["fontFamily"]
    family_ok = family.strip().startswith("system-ui") and "@font-face" not in css and "url(" not in css
    ok = (ring_ok and track_ok and tick_ok and glow_ok and bar_ok and font_ok and color_ok
          and head_ok and strip_ok and family_ok)
    measured = (f"环形 strokeWidth={arc['strokeWidth']} linecap={arc['linecap']} fill={arc['fill']} r={arc['r']} "
                f"stroke={static['arcStroke']} 色标={static['arcStops']}；轨道色={static['trackStroke']} 对底色 {track_contrast:.2f}:1；"
                f"刻度 {len(ticks)} 道、长刻度 {len(major_idx)} 道、长刻度色={static['majorTickStroke']} 对底色 {major_contrast:.2f}:1；"
                f"辉光模糊={static['glowBlur']} 关键帧不透明度={kf}；"
                f"阶段条 宽和={sum(widths):.3f} 高={heights} 圆角={static['rx']} 段间缝={gaps}；百分比字号={static['pctFontSize']}；"
                f"填充色={static['fillColors']}；字体族首项={family.split(',')[0].strip()}，@font-face/url()={'无' if '@font-face' not in css and 'url(' not in css else '有'}")
    measured += f"；头部标记存在={head_ok}；采样点最小间距={min_gap}；采样点问题={strip_bad or '无'}"
    return ok, measured


def check_f1(page, total):
    s = spec()
    circumference = 2 * math.pi * s["radius"]
    rows = []
    worst_dash = 0.0
    worst_angle = 0.0
    glows = []
    zero_hidden = None
    for p in (0.0, 0.25, 0.5, 0.75, 1.0):
        snap = seek(page, p * total)
        dash = snap["dash"][0]
        expect_dash = p * circumference
        expect_angle = (RING_START_DEG + RING_SWEEP_DEG * p) % 360.0
        worst_dash = max(worst_dash, abs(dash - expect_dash))
        worst_angle = max(worst_angle, ang_diff(snap["angle"], expect_angle))
        glows.append(snap["glowOpacity"])
        if p == 0.0:
            zero_hidden = snap["arcOpacity"] == 0 and snap["glowVisibility"] == "hidden"
        rows.append(f"{int(p * 100)}%:描边 {dash:.2f}/{expect_dash:.2f}px, 朝向 {snap['angle']:.2f}°")
    for ms in (400, 800, 1200, 1600, 2000):  # 辉光呼吸的一个多周期
        if ms < total:
            glows.append(seek(page, ms)["glowOpacity"])
    lo, hi = s["glow_range"]
    glow_ok = min(glows) >= lo - 0.002 and max(glows) <= hi + 0.002 and max(glows) - min(glows) >= 0.05
    ok = worst_dash <= 0.5 and worst_angle <= 0.05 and bool(zero_hidden) and glow_ok
    measured = ("；".join(rows) + f"；描边最大偏差 {worst_dash:.3f}px，朝向最大偏差 {worst_angle:.4f}°；"
                f"0% 时描边与辉光都不显示={zero_hidden}；辉光不透明度 {min(glows):.3f}–{max(glows):.3f}（规范 {lo}–{hi}）")
    return ok, measured


def stage_times(stages):
    times = []
    for s in stages:
        times.append(s["start"])
        times.append(s["start"] + s["median"] / 2)
    times.append(stages[-1]["end"])
    return times


def check_f2(page, stages, total):
    worst = 0.0
    worst_spread = 0.0
    max_partial = 0
    bad = []
    rows = []
    head_rows = []
    for t in stage_times(stages):
        snap = seek(page, t)
        partial = 0
        for s, fill in zip(stages, snap["fills"]):
            full = s["median"] / total * BAR_WIDTH
            expect = min(1.0, max(0.0, (t - s["start"]) / s["median"])) * full
            diff = abs(fill["css"] - expect)
            worst = max(worst, diff)
            if diff > 0.5:
                bad.append(f"t={t:g} {s['stage']} 宽 {fill['css']:.3f}≠{expect:.3f}")
            if 0.05 < fill["css"] < full - 0.05:
                partial += 1
        # 头部标记：落在当前填充前沿的右侧 0–12 px 内
        index = next((i for i, st in enumerate(stages) if t < st["end"]), len(stages) - 1)
        lead = snap["fills"][index]["box"]["r"]
        head_x = (snap["head"]["x"] + snap["head"]["r"]) / 2
        head_rows.append((t, head_x, head_x - lead))
        if not 0 <= head_x - lead <= 12:
            bad.append(f"t={t:g} 头部标记偏离填充前沿 {head_x - lead:.2f}px")
        max_partial = max(max_partial, partial)
        spread = max(snap["times"]) - min(snap["times"])
        worst_spread = max(worst_spread, spread)
        rows.append(f"t={t:g}:{[round(f['css'], 2) for f in snap['fills']]}")
    if any(b[1] < a[1] - 1e-6 for a, b in zip(head_rows, head_rows[1:])):
        bad.append("头部标记没有随进度前移")
    ok = not bad and max_partial <= 1 and worst_spread <= 1.0
    measured = ("；".join(rows) + f"；同时增长的段数最多 {max_partial}；宽度最大偏差 {worst:.3f}px；"
                f"头部标记相对填充前沿 {[round(h[2], 1) for h in head_rows]}px；"
                f"全部 {len(snap['times'])} 条动画时间差最大 {worst_spread:.3f}ms；不符={bad or '无'}")
    return ok, measured


def check_f3(page, total):
    circumference = 2 * math.pi * RING_RADIUS

    def frozen(snap):
        return (round(snap["angle"], 4), [round(v, 4) for v in snap["dash"]], [round(f["css"], 4) for f in snap["fills"]],
                snap["pct"], snap["elapsed"], [round(v, 4) for v in snap["times"]], round(snap["glowOpacity"], 4))

    page.evaluate("window.LoadPage.replay()")
    page.wait_for_function("() => document.getAnimations().length >= 5 && document.getAnimations()[0].currentTime >= 1000",
                           timeout=30000)
    page.click("#btn-pause")
    page.wait_for_timeout(150)
    a = page.evaluate(SNAPSHOT_JS)
    page.wait_for_timeout(250)
    b = page.evaluate(SNAPSHOT_JS)
    page.wait_for_timeout(600)
    g = page.evaluate(SNAPSHOT_JS)
    glow_same = round(a["glowOpacity"], 4) == round(b["glowOpacity"], 4) == round(g["glowOpacity"], 4)
    frozen_ok = (frozen(a) == frozen(b) == frozen(g) and glow_same
                 and all(p == "paused" for p in g["plays"]) and g["state"] == "paused")
    page.click("#btn-play")
    page.wait_for_timeout(300)
    c = page.evaluate(SNAPSHOT_JS)
    advance = min(c["times"]) - max(a["times"])
    running_ok = all(p == "running" for p in c["plays"]) and 150.0 <= advance <= 1200.0
    t = min(c["times"])
    dash_err = abs(c["dash"][0] - t / total * circumference)
    angle_err = ang_diff(c["angle"], (RING_START_DEG + RING_SWEEP_DEG * t / total) % 360.0)
    filled = sum(f["css"] for f in c["fills"])
    filled_err = abs(filled - t / total * BAR_WIDTH)
    follow_ok = dash_err <= 4.0 and angle_err <= 5.0 and filled_err <= 4.0

    # —— 连续播完两次：第二次播完要归位（已完成、播放按钮可用、不再空转），
    #    播完后再点播放与重播都从第 0 帧开始 ——
    page.click("#btn-replay")
    wait_finished(page)
    first = page.evaluate(SNAPSHOT_JS)
    page.wait_for_timeout(300)
    first_idle = page.evaluate(SNAPSHOT_JS)["rafCalls"] - first["rafCalls"]
    page.click("#btn-play")
    page.wait_for_timeout(150)
    again = page.evaluate(SNAPSHOT_JS)
    wait_finished(page)
    second = page.evaluate(SNAPSHOT_JS)
    page.wait_for_timeout(300)
    second_idle = page.evaluate(SNAPSHOT_JS)["rafCalls"] - second["rafCalls"]
    page.click("#btn-replay")
    page.wait_for_timeout(150)
    replayed = page.evaluate(SNAPSHOT_JS)
    page.click("#btn-pause")

    done_ok = is_done(first) and is_done(second)
    idle_ok = first_idle == 0 and second_idle == 0
    restart_ok = is_fresh_start(again, total) and is_fresh_start(replayed, total)
    ok = frozen_ok and running_ok and follow_ok and done_ok and idle_ok and restart_ok
    measured = (f"暂停 t={a['times'][0]:.1f}ms 三次读数相同={frozen(a) == frozen(b) == frozen(g)}（朝向 {a['angle']:.2f}°、描边 {a['dash'][0]:.2f}px、"
                f"条宽 {[round(f['css'], 2) for f in a['fills']]}、{a['pct']}）；辉光不透明度 {a['glowOpacity']:.3f}/{b['glowOpacity']:.3f}/{g['glowOpacity']:.3f} "
                f"相隔 600ms 相同={glow_same}；续播 t={t:.1f}ms 前进 {advance:.1f}ms，"
                f"running={all(p == 'running' for p in c['plays'])}；与进度偏差 描边 {dash_err:.2f}px、朝向 {angle_err:.2f}°、已填 {filled_err:.2f}px；"
                f"第 1 次播完 状态={first['state']}/{first['status']} 播放按钮可用={not first['playDisabled']} "
                f"300ms 内新请求帧={first_idle}；播完点播放 t={min(again['times']):.1f}ms 读数 {again['pct']}；"
                f"第 2 次播完 状态={second['state']}/{second['status']} 播放按钮可用={not second['playDisabled']} "
                f"300ms 内新请求帧={second_idle}；播完点重播 t={min(replayed['times']):.1f}ms 读数 {replayed['pct']}")
    return ok, measured


def hover_all(page, stages):
    """依次悬停四段，返回 [(stage, snapshot)]，最后把鼠标移开。"""
    out = []
    for s in stages:
        page.hover("#hit-" + s["stage"])
        page.wait_for_timeout(120)
        out.append((s, page.evaluate(SNAPSHOT_JS)))
    page.mouse.move(2, 2)
    page.wait_for_timeout(120)
    return out, page.evaluate(SNAPSHOT_JS)


def check_v3(page, stages, total):
    seek(page, stages[1]["end"])
    hovers, _after = hover_all(page, stages)
    _cx, _cy, _inner, ring_box = ring_geometry(hovers[0][1])
    bar = union([t["box"] for t in hovers[0][1]["tracks"]])
    ctl = hovers[0][1]["controls"]
    view = hovers[0][1]["view"]
    viewport = {"x": 0, "y": 0, "r": view["innerW"], "b": view["innerH"]}
    bad = []
    rows = []
    for s, snap in hovers:
        tip = snap["tip"]["box"]
        ok_i = (not snap["tip"]["hidden"] and inside(tip, viewport)
                and tip["x"] >= bar["x"] - 0.5 and tip["r"] <= bar["r"] + 0.5
                and not hits(tip, ring_box) and not hits(tip, bar) and not hits(tip, ctl))
        if not ok_i:
            bad.append(s["stage"])
        rows.append(f"{s['label']}{box_str(tip)}")
    ok = not bad
    measured = "；".join(rows) + f"；阶段条 x={bar['x']:.0f}–{bar['r']:.0f}；不合规={bad or '无'}"
    return ok, measured


def check_f4(page, stages, total):
    seek(page, stages[1]["end"])
    hovers, after = hover_all(page, stages)
    bad = []
    rows = []
    for s, snap in hovers:
        if not tip_matches(s, snap):
            bad.append(s["stage"])
        rows.append(snap["tip"]["text"].replace("\n", "｜"))
    hidden_after = after["tip"]["hidden"]

    # 键盘：先点一下页面空白处把焦点起点放回文档开头，再用 Tab 依次聚焦四段，最后 Tab 到下一个可聚焦元素
    page.mouse.click(2, 2)
    kbd_bad = []
    kbd_rows = []
    for s in stages:
        page.keyboard.press("Tab")
        page.wait_for_timeout(120)
        snap = page.evaluate(SNAPSHOT_JS)
        if snap["active"] != "hit-" + s["stage"] or not tip_matches(s, snap):
            kbd_bad.append(s["stage"])
        kbd_rows.append(f"{snap['active']}→{'弹出' if not snap['tip']['hidden'] else '未弹出'}")
    page.keyboard.press("Tab")
    page.wait_for_timeout(120)
    left = page.evaluate(SNAPSHOT_JS)
    blur_ok = left["tip"]["hidden"] and not left["active"].startswith("hit-")
    ok = not bad and hidden_after and not kbd_bad and blur_ok
    measured = ("；".join(rows) + f"；移开后隐藏={hidden_after}；键盘 " + "，".join(kbd_rows)
                + f"；再 Tab 焦点={left['active']} 提示框隐藏={left['tip']['hidden']}；"
                f"不符={sorted(set(bad + kbd_bad)) or '无'}")
    return ok, measured


def check_q1(page, stages, total):
    rows = []
    worst = 0.0
    for k in range(1, len(stages) + 1):
        cum = stages[k - 1]["end"]
        snap = seek(page, cum)
        total_px = sum(t["box"]["w"] for t in snap["tracks"])
        filled_px = sum(f["box"]["w"] for f in snap["fills"])
        expect_px = cum / total * total_px
        diff = abs(filled_px - expect_px)
        worst = max(worst, diff)
        rows.append(f"前{k}段 {filled_px:.2f}/{expect_px:.2f}px")
    ok = worst <= 1.0
    measured = "；".join(rows) + f"；四段条宽之和 {total_px:.2f}px；最大偏差 {worst:.3f}px"
    return ok, measured


def check_q2(page, stages, total):
    bad = []
    rows = []
    for t in stage_times(stages):
        snap = seek(page, t)
        want_pct = f"{js_round(t / total * 100)}%"
        want_elapsed = f"累计 {js_round(t)} ms / {total} ms"
        if snap["pct"] != want_pct or snap["elapsed"] != want_elapsed:
            bad.append(f"t={t:g} 百分比 {snap['pct']}≠{want_pct}")
        rows.append(f"t={t:g}:{snap['pct']}")
    cum3 = stages[2]["end"]

    # 实播到末段：点重播，等进入第四段后点暂停
    page.click("#btn-replay")
    page.wait_for_function("ms => document.getAnimations()[0].currentTime >= ms", arg=cum3 + 150, timeout=30000)
    page.click("#btn-pause")
    page.wait_for_timeout(150)
    mid = page.evaluate(SNAPSHOT_JS)
    t_mid = min(mid["times"])
    mid_pct = js_round(t_mid / total * 100)
    last_full = stages[3]["median"] / total * BAR_WIDTH
    mid_ok = (mid["pct"] == f"{mid_pct}%" and mid["elapsed"] == f"累计 {js_round(t_mid)} ms / {total} ms"
              and cum3 / total * 100 <= mid_pct < 100 and mid["now"] == stages[3]["label"] + "中"
              and 0.05 < mid["fills"][3]["css"] < last_full - 0.05)
    if not mid_ok:
        bad.append(f"末段暂停 t={t_mid:.1f} 读数 {mid['pct']} {mid['now']}")

    # 再点播放，实播到结束
    page.click("#btn-play")
    page.wait_for_function("() => document.getAnimations().every((a) => a.playState === 'finished')", timeout=30000)
    page.wait_for_timeout(150)
    end = page.evaluate(SNAPSHOT_JS)
    end_ok = (end["pct"] == "100%" and end["elapsed"] == f"累计 {total} ms / {total} ms" and end["state"] == "finished"
              and all(abs(f["css"] - s["median"] / total * BAR_WIDTH) <= 0.05 for f, s in zip(end["fills"], stages))
              and abs(end["dash"][0] - 2 * math.pi * RING_RADIUS) <= 0.5)
    if not end_ok:
        bad.append(f"播完读数 {end['pct']} {end['elapsed']} state={end['state']}")
    ok = not bad and mid_ok and end_ok
    measured = ("；".join(rows) + f"；实播到末段 t={t_mid:.1f}ms 读 {mid['pct']} {mid['now']}；"
                f"实播到结束读 {end['pct']} {end['elapsed']} state={end['state']}；不符={bad or '无'}")
    return ok, measured


# ———————————————————— 本地服务与主流程 ————————————————————

def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class LocalServer:
    """用 python -m http.server 起一个只监听本机回环地址的静态服务。"""

    def __init__(self, directory):
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}/"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(self.port), "--bind", "127.0.0.1", "--directory", str(directory)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=str(directory))
        deadline = time.time() + 20
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"http.server 提前退出，退出码 {self.proc.returncode}")
            try:
                with urllib.request.urlopen(self.base, timeout=2) as resp:
                    if resp.status == 200:
                        return
            except OSError:
                pass
            if time.time() > deadline:
                raise RuntimeError("http.server 20 秒内没有就绪")
            time.sleep(0.2)

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def run_page(page, mode, stages, total, probe):
    suffix = f"[{mode}]"
    page.goto(probe["url"])
    page.wait_for_selector("#ring-arc")
    page.wait_for_timeout(150)
    static = page.evaluate(STATIC_JS)
    probe["static"] = static

    def add(cid, fn, *args):
        run(cid + suffix, NAMES[cid], fn, *args)

    add("V1", check_v1, page, total)
    add("V2", check_v2, page, static)
    add("V3", check_v3, page, stages, total)
    add("F1", check_f1, page, total)
    add("F2", check_f2, page, stages, total)
    add("F3", check_f3, page, total)
    add("F4", check_f4, page, stages, total)
    add("Q1", check_q1, page, stages, total)
    add("Q2", check_q2, page, stages, total)

    base = urllib.parse.unquote(probe["base"]).lower()
    external = [u for u in probe["requests"] if not urllib.parse.unquote(u).lower().startswith(base)
                and not u.startswith("data:")]
    probe["external"] = len(external)
    probe["errors"] = list(probe["console_errors"])
    probe["canvas"] = static["canvasLike"]
    probe["titles"] = [static["title"], static["h1"]]
    print(f"#  {mode}: 请求 {len(probe['requests'])} 个（外部 {len(external)} 个），"
          f"控制台 error {len(probe['errors'])} 条，canvas/img/image {static['canvasLike']} 个", flush=True)


def check_q3(probes):
    text = read_text(REF / "README.md")
    cmds = ["python -m http.server 4173 --directory 03-reference", "python 04-rubric/check.py", "03-reference/index.html",
            "pip install playwright", "playwright install chromium"]
    hit = [c in text for c in cmds]
    ext = sum(p["external"] for p in probes.values())
    errs = sum(len(p["errors"]) for p in probes.values())
    canv = sum(p["canvas"] for p in probes.values())
    ok = all(hit) and ext == 0 and errs == 0 and canv == 0
    detail = {m: p["errors"] for m, p in probes.items() if p["errors"]}
    measured = (f"README 命中命令 {sum(hit)}/{len(cmds)}；外部请求 {ext}；控制台 error {errs}；canvas/img/image {canv}"
                + (f"；error 明细={detail}" if detail else ""))
    return ok, measured


def main():
    for stream in (sys.stdout, sys.stderr):
        # 控制台编码放不下中文时改用 UTF-8，并在任何编码下都不因个别字符崩掉
        try:
            "判据".encode(stream.encoding or "utf-8")
        except (UnicodeEncodeError, LookupError):
            try:
                stream.reconfigure(encoding="utf-8")
            except (AttributeError, ValueError):
                pass
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    print(f"# 判定目录：{TASK}", flush=True)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        # 页面类判据一条都不能跳过：缺依赖就打印安装命令并以非零码结束
        print("缺少 Playwright，页面类判据无法执行。请先安装：", flush=True)
        print("  pip install playwright", flush=True)
        print("  playwright install chromium", flush=True)
        record(False, "S0", "运行环境", f"未安装 Playwright：{exc}；页面类判据未执行")
        return 1

    run("S1", NAMES["S1"], check_s1)
    try:
        _header, _rows, stages, total = load_stages()
    except Exception as exc:  # noqa: BLE001
        record(False, "S0", "读取 load_stages.csv", f"异常：{type(exc).__name__}: {exc}")
        return 1
    run("S3", NAMES["S3"], check_s3)
    run("S5", NAMES["S5"], check_s5)

    probes = {}
    server = None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for mode in ("file", "http"):
                if mode == "http":
                    server = LocalServer(REF)
                probe = {"base": (REF / "index.html").as_uri().rsplit("/", 1)[0] + "/", "requests": [], "console_errors": []}
                if mode == "http":
                    probe["base"] = server.base
                probe["url"] = probe["base"] + "index.html"
                context = browser.new_context(viewport={"width": 1024, "height": 768}, device_scale_factor=1)
                context.add_init_script(RAF_COUNTER_JS)
                page = context.new_page()
                page.on("request", lambda req, p=probe: p["requests"].append(req.url))
                page.on("console", lambda msg, p=probe: p["console_errors"].append(msg.text) if msg.type == "error" else None)
                page.on("pageerror", lambda err, p=probe: p["console_errors"].append(str(err)))
                print(f"# —— {mode}：{probe['url']} ——", flush=True)
                try:
                    run_page(page, mode, stages, total, probe)
                finally:
                    context.close()
                    if server is not None:
                        server.close()
                        server = None
                probes[mode] = probe
            browser.close()
    except Exception as exc:  # noqa: BLE001
        print("页面类判据执行中断。若报缺少浏览器，请执行：playwright install chromium", flush=True)
        record(False, "S0", "浏览器或本地服务", f"异常：{type(exc).__name__}: {exc}")
        return 1
    finally:
        if server is not None:
            server.close()

    run("Q3", NAMES["Q3"], check_q3, probes)
    for mode in ("file", "http"):
        run("S4" + f"[{mode}]", NAMES["S4"], check_s4, probes[mode]["static"])
    run("S2", NAMES["S2"], check_s2)

    passed = sum(1 for r in RESULTS if r[0])
    failed = len(RESULTS) - passed
    print(f"# 合计 {len(RESULTS)} 条：通过 {passed}，失败 {failed}", flush=True)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
