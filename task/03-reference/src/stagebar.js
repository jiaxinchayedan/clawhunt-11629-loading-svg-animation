/*
 * stagebar.js —— 手写。
 * 阶段条：四段的条宽按各阶段中位耗时占总时长的比例分配（条宽之和 864，段间留缝 6）。
 * 每段填充 rect 的宽度由一条 Web Animations API 动画驱动：时间轴与环形同长（全长），
 * 在自己的时间窗内从 0 线性长到满宽，窗前保持 0、窗后保持满宽。
 * 同一时间轴还驱动：填充前沿的头部标记、每段的状态图标（待开始 / 进行中 / 已完成对勾）、
 * 标签由灰转墨。全部是时间轴时间的纯函数，暂停即冻结。
 * 段下方是三次采样的小图例：三个点按采样值从小到大排成一行，中位数实心，两两间距不小于 9。
 */
(function (global) {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var EXPO_OUT = 'cubic-bezier(0.16, 1, 0.3, 1)';
  var EXPO_IN = 'cubic-bezier(0.7, 0, 0.84, 0)';
  var STRIP_MIN_GAP = 9;
  var BAR = {
    x: 23, y: 458, width: 864, gap: 6, height: 22, radius: 11,
    nameDy: 24, msDy: 42, stripDy: 62, hitTop: 8, hitBottom: 74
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

  function create(layer, stages, totalMs) {
    var root = el('g', { id: 'stagebar', 'class': 'stagebar' });
    var anims = [];
    var segs = [];
    var options = { duration: totalMs, fill: 'both', easing: 'linear' };

    function animate(node, frames) {
      var a = node.animate(frames, options);
      a.pause();
      a.currentTime = 0;
      anims.push(a);
      return a;
    }

    var left = BAR.x;
    var headFrames = [];
    stages.forEach(function (stage, i) {
      var w = stage.medianMs / totalMs * BAR.width;
      var start = stage.startMs / totalMs;
      var end = stage.endMs / totalMs;
      var last = i === stages.length - 1;
      // 最后一段的完成动作要在总时长内做完，所以提前 300 ms 开始
      var doneAt = last ? (totalMs - 300) / totalMs : end;
      var iconX = left + 9;
      var iconY = BAR.y + BAR.height + BAR.nameDy - 5;

      var track = el('rect', { id: 'track-' + stage.stage, 'class': 'seg-track', x: left, y: BAR.y, width: w, height: BAR.height, rx: BAR.radius, ry: BAR.radius });
      var fill = el('rect', { id: 'fill-' + stage.stage, 'class': 'seg-fill', x: left, y: BAR.y, width: 0, height: BAR.height, rx: BAR.radius, ry: BAR.radius });
      root.appendChild(track);
      root.appendChild(fill);

      var g = el('g', { id: 'seg-' + stage.stage, 'class': 'seg', 'data-stage': stage.stage });
      var outline = el('rect', { 'class': 'seg-outline', x: left + 1.5, y: BAR.y + 1.5, width: Math.max(0, w - 3), height: BAR.height - 3, rx: BAR.radius - 1.5, ry: BAR.radius - 1.5 });
      var icon = el('g', { 'class': 'seg-state', transform: 'translate(' + iconX + ' ' + iconY + ')' });
      var pending = el('circle', { 'class': 'st-pending', cx: 0, cy: 0, r: 4.5 });
      var active = el('circle', { 'class': 'st-active', cx: 0, cy: 0, r: 4.5 });
      var done = el('path', { 'class': 'st-done', d: 'M-4.5 0.5 L-1.5 3.5 L4.5 -3.5' });
      icon.appendChild(pending);
      icon.appendChild(active);
      icon.appendChild(done);

      // 名称与中位耗时分两行：最窄的一段也放得下「名称 + 耗时」并排
      var label = el('g', { 'class': 'seg-label' });
      label.appendChild(el('text', { 'class': 'seg-name', x: left + 22, y: BAR.y + BAR.height + BAR.nameDy }, stage.label));
      label.appendChild(el('text', { 'class': 'seg-ms', x: left + 22, y: BAR.y + BAR.height + BAR.msDy }, stage.medianMs + ' ms'));

      var hit = el('rect', {
        id: 'hit-' + stage.stage,
        'class': 'seg-hit',
        x: left,
        y: BAR.y - BAR.hitTop,
        width: w,
        height: BAR.height + BAR.hitTop + BAR.hitBottom,
        tabindex: 0,
        'aria-describedby': 'tip'
      });
      g.appendChild(outline);
      g.appendChild(icon);
      g.appendChild(label);
      g.appendChild(hit);
      root.appendChild(g);

      // —— 三次采样的小图例 ——
      var stripY = BAR.y + BAR.height + BAR.stripDy;
      var strip = el('g', { 'class': 'seg-strip' });
      strip.appendChild(el('line', { 'class': 'strip-line', x1: left + 2, y1: stripY, x2: left + w - 2, y2: stripY }));
      var top = Math.max.apply(null, stage.samplesMs) * 1.08;
      // 三个点按采样值从小到大排成一行；先按比例落点，再把两两间距拉开到至少 9，
      // 保证不重叠（三次采样的中位数就是中间那个点）
      var sorted = stage.samplesMs.slice().sort(function (a, b) { return a - b; });
      var xs = sorted.map(function (value) { return left + 6 + (value / top) * (w - 12); });
      var i;
      for (i = 1; i < xs.length; i += 1) {
        if (xs[i] - xs[i - 1] < STRIP_MIN_GAP) {
          xs[i] = xs[i - 1] + STRIP_MIN_GAP;
        }
      }
      for (i = xs.length - 2; i >= 0; i -= 1) {
        if (xs[i + 1] - xs[i] < STRIP_MIN_GAP) {
          xs[i] = xs[i + 1] - STRIP_MIN_GAP;
        }
      }
      sorted.forEach(function (value, k) {
        var isMedian = value === stage.medianMs;
        strip.appendChild(el('circle', { 'class': isMedian ? 'strip-dot is-median' : 'strip-dot', cx: xs[k], cy: stripY, r: isMedian ? 4 : 3.5 }));
      });
      root.appendChild(strip);

      // —— 动画 ——
      var full = w.toFixed(3) + 'px';
      var fillFrames = [{ width: '0px', offset: 0 }];
      if (stage.startMs > 0) {
        fillFrames.push({ width: '0px', offset: start });
      }
      fillFrames.push({ width: full, offset: end });
      if (!last) {
        fillFrames.push({ width: full, offset: 1 });
      }
      animate(fill, fillFrames);

      var labelFrames = [{ fill: 'var(--ink-2)', offset: 0 }];
      if (stage.startMs > 0) {
        labelFrames.push({ fill: 'var(--ink-2)', offset: start });
      }
      labelFrames.push({ fill: 'var(--ink)', offset: Math.min(1, start + 200 / totalMs) });
      if (start + 200 / totalMs < 1) {
        labelFrames.push({ fill: 'var(--ink)', offset: 1 });
      }
      animate(label, labelFrames);

      var pendingFrames = [{ opacity: 1, offset: 0 }];
      if (stage.startMs > 0) {
        pendingFrames.push({ opacity: 1, offset: start });
      }
      pendingFrames.push({ opacity: 0, offset: Math.min(1, start + 100 / totalMs) });
      if (start + 100 / totalMs < 1) {
        pendingFrames.push({ opacity: 0, offset: 1 });
      }
      animate(pending, pendingFrames);

      var activeFrames = [{ transform: 'scale(0)', offset: 0, easing: EXPO_OUT }];
      if (stage.startMs > 0) {
        activeFrames.push({ transform: 'scale(0)', offset: start, easing: EXPO_OUT });
      }
      activeFrames.push({ transform: 'scale(1)', offset: Math.min(1, start + 260 / totalMs) });
      activeFrames.push({ transform: 'scale(1)', offset: doneAt, easing: EXPO_IN });
      activeFrames.push({ transform: 'scale(0)', offset: Math.min(1, doneAt + 120 / totalMs) });
      if (doneAt + 120 / totalMs < 1) {
        activeFrames.push({ transform: 'scale(0)', offset: 1 });
      }
      animate(active, activeFrames);

      var doneFrames = [{ opacity: 0, transform: 'scale(0.4)', offset: 0, easing: EXPO_OUT }];
      if (doneAt > 0) {
        doneFrames.push({ opacity: 0, transform: 'scale(0.4)', offset: doneAt, easing: EXPO_OUT });
      }
      doneFrames.push({ opacity: 1, transform: 'scale(1)', offset: Math.min(1, doneAt + 300 / totalMs) });
      if (doneAt + 300 / totalMs < 1) {
        doneFrames.push({ opacity: 1, transform: 'scale(1)', offset: 1 });
      }
      animate(done, doneFrames);

      headFrames.push({ transform: 'translateX(' + (left + 3).toFixed(3) + 'px)', offset: start });
      headFrames.push({ transform: 'translateX(' + (left + 3 + w + BAR.gap).toFixed(3) + 'px)', offset: end });
      segs.push({ stage: stage.stage, group: g, track: track, fill: fill, hit: hit, label: label, left: left, width: w });
      left += w + BAR.gap;
    });

    // —— 头部标记：位置分段线性（跨段不留跳变），开头弹入、结尾收起 ——
    var head = el('g', { id: 'bar-head', 'class': 'bar-head' });
    var headAt = el('g', { transform: 'translate(0 ' + (BAR.y + BAR.height / 2) + ')' });
    var headDot = el('circle', { 'class': 'bar-head-dot', cx: 0, cy: 0, r: 6.5 });
    headAt.appendChild(headDot);
    head.appendChild(headAt);
    root.appendChild(head);
    animate(head, headFrames);
    animate(headDot, [
      { transform: 'scale(0)', offset: 0, easing: EXPO_OUT },
      { transform: 'scale(1)', offset: 300 / totalMs },
      { transform: 'scale(1)', offset: (totalMs - 260) / totalMs, easing: EXPO_IN },
      { transform: 'scale(0)', offset: 1 }
    ]);

    layer.appendChild(root);

    return {
      root: root,
      anims: anims,
      segs: segs,
      head: head,
      box: BAR
    };
  }

  global.StageBar = { create: create, spec: BAR };
})(window);
