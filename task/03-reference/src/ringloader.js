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
