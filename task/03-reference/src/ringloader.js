/*
 * ringloader.js —— 本文件由 tools/seedstages.py 合成（种子 20261223），请勿手改。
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
    seed: 20261223,
    ranges: {"connect": [480, 800], "auth": [700, 1100], "fetch": [1700, 2400], "render": [1200, 1800]},
    stages: [
      { stage: 'connect', label: '连接', medianMs: 540, samplesMs: [800, 520, 540], startMs: 0, endMs: 540 },
      { stage: 'auth', label: '鉴权', medianMs: 770, samplesMs: [760, 770, 800], startMs: 540, endMs: 1310 },
      { stage: 'fetch', label: '取数', medianMs: 2350, samplesMs: [2400, 2050, 2350], startMs: 1310, endMs: 3660 },
      { stage: 'render', label: '渲染', medianMs: 1410, samplesMs: [1210, 1650, 1410], startMs: 3660, endMs: 5070 }
    ],
    totalMs: 5070
  };

  var RING = {
    cx: 464, cy: 171, radius: 132, strokeWidth: 20, startDeg: -90, sweepDeg: 720,
    tickCount: 60, tickInner: 150, tickMinor: 156, tickMajor: 161,
    pctY: 12, nowY: 42, glowPeriod: 1600
  };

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
    var total = LOAD_STAGES.totalMs;
    var defs = el('defs', {});
    var grad = el('linearGradient', { id: 'arc-grad', x1: '0%', y1: '0%', x2: '100%', y2: '100%' });
    grad.appendChild(el('stop', { id: 'arc-stop-from', offset: '0%', 'stop-color': '#6C93FF' }));
    grad.appendChild(el('stop', { id: 'arc-stop-to', offset: '100%', 'stop-color': '#2456E8' }));
    var blur = el('filter', { id: 'arc-glow', filterUnits: 'userSpaceOnUse', x: -230, y: -230, width: 460, height: 460 });
    blur.appendChild(el('feGaussianBlur', { stdDeviation: 7 }));
    defs.appendChild(grad);
    defs.appendChild(blur);

    var g = el('g', { transform: 'translate(' + RING.cx + ' ' + RING.cy + ')' });
    var ticks = el('g', { id: 'ring-ticks', 'class': 'ring-ticks' });
    for (var i = 0; i < RING.tickCount; i += 1) {
      var major = i % 5 === 0;
      ticks.appendChild(el('line', {
        'class': major ? 'ring-tick is-major' : 'ring-tick',
        x1: 0, y1: -RING.tickInner, x2: 0, y2: -(major ? RING.tickMajor : RING.tickMinor),
        transform: 'rotate(' + (i * 360 / RING.tickCount) + ')'
      }));
    }
    var track = el('circle', { id: 'ring-track', 'class': 'ring-track', cx: 0, cy: 0, r: RING.radius });
    var glow = el('circle', { id: 'ring-glow', 'class': 'ring-glow', cx: 0, cy: 0, r: RING.radius, filter: 'url(#arc-glow)' });
    var arc = el('circle', { id: 'ring-arc', 'class': 'ring-arc', cx: 0, cy: 0, r: RING.radius, stroke: 'url(#arc-grad)' });
    var pct = el('text', { id: 'pct', 'class': 'pct', x: 0, y: RING.pctY, 'text-anchor': 'middle' }, '0%');
    var now = el('text', { id: 'stage-now', 'class': 'stage-now', x: 0, y: RING.nowY, 'text-anchor': 'middle' }, '');
    g.appendChild(ticks);
    g.appendChild(track);
    g.appendChild(glow);
    g.appendChild(arc);
    g.appendChild(pct);
    g.appendChild(now);
    layer.appendChild(defs);
    layer.appendChild(g);

    var circumference = 2 * Math.PI * RING.radius;
    var c = circumference.toFixed(3);
    var endDeg = RING.startDeg + RING.sweepDeg;
    var options = { duration: total, fill: 'both', easing: 'linear' };

    function animateArc(node) {
      // 描边长度（stroke-dasharray）与朝向（rotate）由同一条动画按进度驱动
      var a = node.animate([
        { strokeDasharray: '0 ' + c, transform: 'rotate(' + RING.startDeg + 'deg)' },
        { strokeDasharray: c + ' 0', transform: 'rotate(' + endDeg + 'deg)' }
      ], options);
      a.pause();
      a.currentTime = 0;
      return a;
    }
    var anim = animateArc(arc);
    var glowArc = animateArc(glow);

    // 辉光随时间轴轻微呼吸（周期约 1.6 秒），是时间轴时间的纯函数，暂停即冻结
    var breath = [];
    var steps = 48;
    for (var k = 0; k <= steps; k += 1) {
      var offset = k / steps;
      breath.push({
        opacity: (0.28 + 0.07 * Math.sin(2 * Math.PI * offset * total / RING.glowPeriod)).toFixed(3),
        offset: offset
      });
    }
    var glowBreath = glow.animate(breath, options);
    glowBreath.pause();
    glowBreath.currentTime = 0;

    function setProgress(progress) {
      // 进度为 0 时圆头线帽会画出一个点，这里直接隐藏描边
      var visible = progress > 0 ? '1' : '0';
      arc.style.opacity = visible;
      glow.style.visibility = progress > 0 ? 'visible' : 'hidden';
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
      anims: [anim, glowArc, glowBreath],
      arc: arc,
      circumference: circumference,
      setProgress: setProgress,
      setReadout: setReadout
    };
  }

  global.LOAD_STAGES = LOAD_STAGES;
  global.RingLoader = { create: create, spec: RING };
})(window);
