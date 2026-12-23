/*
 * stagebar.js —— 手写。
 * 阶段条：四段的条宽按各阶段中位耗时占总时长的比例分配；每段填充 rect 的宽度
 * 由一条 Web Animations API 动画驱动：时间轴与环形同长（全长），在自己的时间窗内
 * 从 0 线性长到满宽，窗前保持 0、窗后保持满宽。悬停命中区是覆盖条与标签的透明 rect。
 */
(function (global) {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var BAR = { x: 300, y: 150, width: 540, height: 28, radius: 8, hitTop: 6, hitBottom: 50 };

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
    var defs = el('defs', {});
    var clip = el('clipPath', { id: 'bar-clip' });
    clip.appendChild(el('rect', { x: BAR.x, y: BAR.y, width: BAR.width, height: BAR.height, rx: BAR.radius, ry: BAR.radius }));
    defs.appendChild(clip);
    root.appendChild(defs);

    var title = el('text', { 'class': 'bar-title', x: BAR.x, y: BAR.y - 22 }, '阶段进度 · 条宽按各阶段中位耗时分配');
    var elapsed = el('text', { id: 'elapsed', 'class': 'bar-elapsed', x: BAR.x + BAR.width, y: BAR.y - 22, 'text-anchor': 'end' }, '');
    root.appendChild(title);
    root.appendChild(elapsed);

    var trackLayer = el('g', { 'clip-path': 'url(#bar-clip)' });
    root.appendChild(trackLayer);

    var anims = [];
    var segs = [];
    var active = -1;

    stages.forEach(function (stage, i) {
      var x = BAR.x + stage.startMs / totalMs * BAR.width;
      var w = stage.medianMs / totalMs * BAR.width;
      var cx = x + w / 2;

      var g = el('g', { id: 'seg-' + stage.stage, 'class': 'seg', 'data-stage': stage.stage });
      var track = el('rect', { id: 'track-' + stage.stage, 'class': 'seg-track', x: x, y: BAR.y, width: w, height: BAR.height });
      var fill = el('rect', { id: 'fill-' + stage.stage, 'class': 'seg-fill', x: x, y: BAR.y, width: 0, height: BAR.height });
      trackLayer.appendChild(track);
      trackLayer.appendChild(fill);

      var outline = el('rect', { 'class': 'seg-outline', x: x + 1, y: BAR.y + 1, width: Math.max(0, w - 2), height: BAR.height - 2, rx: BAR.radius - 1, ry: BAR.radius - 1 });
      var name = el('text', { 'class': 'seg-name', x: cx, y: BAR.y + BAR.height + 24, 'text-anchor': 'middle' }, stage.label);
      var ms = el('text', { 'class': 'seg-ms', x: cx, y: BAR.y + BAR.height + 42, 'text-anchor': 'middle' }, stage.medianMs + ' ms');
      var hit = el('rect', {
        id: 'hit-' + stage.stage,
        'class': 'seg-hit',
        x: x,
        y: BAR.y - BAR.hitTop,
        width: w,
        height: BAR.height + BAR.hitTop + BAR.hitBottom,
        tabindex: 0,
        'aria-describedby': 'tip'
      });
      g.appendChild(outline);
      g.appendChild(name);
      g.appendChild(ms);
      g.appendChild(hit);
      root.appendChild(g);

      // 用关键帧偏移而不是 delay：五条动画因此等长、同起点，暂停后再播放不会各自回卷。
      var full = w.toFixed(3) + 'px';
      var frames = [{ width: '0px', offset: 0 }];
      if (stage.startMs > 0) {
        frames.push({ width: '0px', offset: stage.startMs / totalMs });
      }
      frames.push({ width: full, offset: stage.endMs / totalMs });
      if (stage.endMs < totalMs) {
        frames.push({ width: full, offset: 1 });
      }
      var anim = fill.animate(frames, { duration: totalMs, fill: 'both', easing: 'linear' });
      anim.pause();
      anim.currentTime = 0;

      anims.push(anim);
      segs.push({ stage: stage.stage, group: g, track: track, fill: fill, hit: hit, name: name, ms: ms, x: x, width: w });
    });

    layer.appendChild(root);

    function setActive(index) {
      if (index === active) {
        return;
      }
      active = index;
      segs.forEach(function (seg, i) {
        seg.group.classList.toggle('is-active', i === index);
        seg.group.classList.toggle('is-done', i < index);
      });
    }

    function setElapsed(ms, total) {
      var text = '累计 ' + ms + ' ms / ' + total + ' ms';
      if (elapsed.textContent !== text) {
        elapsed.textContent = text;
      }
    }

    return {
      root: root,
      anims: anims,
      segs: segs,
      box: BAR,
      setActive: setActive,
      setElapsed: setElapsed
    };
  }

  global.StageBar = { create: create, spec: BAR };
})(window);
