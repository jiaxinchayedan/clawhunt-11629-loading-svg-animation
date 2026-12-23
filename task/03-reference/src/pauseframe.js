/*
 * pauseframe.js —— 手写。
 * 冻结帧控制器：把入场、环形、辉光、阶段条（填充、头部标记、状态图标、标签）全部
 * Web Animations API 动画当成一条时间轴，播放、暂停、重播、定位都作用在全部动画上；
 * 读数（百分比、累计时长、当前阶段）每一帧从动画的 currentTime 取值，暂停后停在当前帧不动。
 * 悬停或键盘聚焦阶段段时，在该段上方弹出提示框，写阶段名、中位耗时与三次采样。
 */
(function (global) {
  'use strict';

  var EXPO_OUT = 'cubic-bezier(0.16, 1, 0.3, 1)';
  var data = global.LOAD_STAGES;
  var stages = data.stages;
  var total = data.totalMs;

  var stageEl = document.getElementById('stage');
  var figure = document.getElementById('figure');
  var tip = document.getElementById('tip');
  var tipName = document.getElementById('tip-name');
  var tipMedian = document.getElementById('tip-median');
  var tipSamples = document.getElementById('tip-samples');
  var statusEl = document.getElementById('status');
  var elapsedEl = document.getElementById('elapsed');
  var btnPlay = document.getElementById('btn-play');
  var btnPause = document.getElementById('btn-pause');
  var btnReplay = document.getElementById('btn-replay');

  var ring = global.RingLoader.create(document.getElementById('ring-layer'));
  var bar = global.StageBar.create(document.getElementById('bar-layer'), stages, total);

  // 入场：每次播放都从同一起点开始，整台先快后慢落位；是时间轴时间的纯函数
  var entrance = stageEl.animate([
    { transform: 'translateY(10px) scale(0.988)', easing: EXPO_OUT },
    { transform: 'translateY(0px) scale(1)', offset: 700 / total },
    { transform: 'translateY(0px) scale(1)', offset: 1 }
  ], { duration: total, fill: 'both', easing: 'linear' });
  entrance.pause();
  entrance.currentTime = 0;

  var anims = ring.anims.concat(bar.anims, [entrance]);

  var STATE_TEXT = { playing: '播放中', paused: '已暂停', finished: '已完成' };
  var state = 'paused';
  var rafId = 0;
  var tipIndex = -1;

  function clamp(value, lo, hi) {
    return Math.min(hi, Math.max(lo, value));
  }

  function now() {
    var t = ring.anim.currentTime;
    return clamp(t === null || t === undefined ? 0 : t, 0, total);
  }

  function stageIndexAt(t) {
    for (var i = 0; i < stages.length; i += 1) {
      if (t < stages[i].endMs) {
        return i;
      }
    }
    return stages.length - 1;
  }

  function sync() {
    var t = now();
    var progress = t / total;
    var done = t >= total;
    var index = stageIndexAt(t);
    ring.setProgress(progress);
    ring.setReadout(Math.round(progress * 100) + '%', done ? '加载完成' : stages[index].label + '中');
    var elapsed = '累计 ' + Math.round(t) + ' ms / ' + total + ' ms';
    if (elapsedEl.textContent !== elapsed) {
      elapsedEl.textContent = elapsed;
    }
  }

  function renderState() {
    stageEl.setAttribute('data-state', state);
    statusEl.textContent = STATE_TEXT[state];
    btnPlay.disabled = state === 'playing';
    btnPause.disabled = state !== 'playing';
  }

  function loop() {
    if (state === 'playing' && now() >= total) {
      markFinished();
      return;
    }
    sync();
    if (state === 'playing') {
      rafId = requestAnimationFrame(loop);
    }
  }

  function startLoop() {
    cancelAnimationFrame(rafId);
    rafId = requestAnimationFrame(loop);
  }

  function stopLoop() {
    cancelAnimationFrame(rafId);
    rafId = 0;
  }

  function seek(ms) {
    var t = clamp(Number(ms) || 0, 0, total);
    anims.forEach(function (anim) {
      anim.pause();
      anim.currentTime = t;
    });
    stopLoop();
    state = t >= total ? 'finished' : 'paused';
    sync();
    renderState();
  }

  function play() {
    if (now() >= total) {
      seek(0);
    }
    anims.forEach(function (anim) {
      anim.play();
    });
    state = 'playing';
    sync();
    renderState();
    startLoop();
  }

  function pause() {
    // 先读出点击这一刻的时间，再把全部动画都钉在这个时间上：
    // 只调 pause() 的话，动画要到下一帧才定住，会比读数多走一帧。
    var t = now();
    anims.forEach(function (anim) {
      anim.pause();
      anim.currentTime = t;
    });
    stopLoop();
    state = 'paused';
    sync();
    renderState();
  }

  function replay() {
    seek(0);
    play();
  }

  function markFinished() {
    if (state !== 'playing') {
      return;
    }
    if (ring.anim.playState !== 'finished' && now() < total) {
      return;
    }
    state = 'finished';
    stopLoop();
    sync();
    renderState();
  }

  // finished 这个 promise 只兑现一次，第二次播完不会再触发；finish 事件每次播完都会发。
  // loop() 里另有一道兜底：动画走到头就置为已完成，不再空转。
  ring.anim.addEventListener('finish', markFinished);

  btnPlay.addEventListener('click', play);
  btnPause.addEventListener('click', pause);
  btnReplay.addEventListener('click', replay);

  // —— 悬停 / 键盘聚焦提示框 ——
  function showTip(index) {
    var stage = stages[index];
    tipName.textContent = stage.label;
    tipMedian.textContent = stage.medianMs + ' ms';
    tipSamples.textContent = stage.samplesMs.join(' / ') + ' ms';
    tip.hidden = false;
    tipIndex = index;
    placeTip(index);
  }

  function placeTip(index) {
    var hit = bar.segs[index].hit.getBoundingClientRect();
    var firstTrack = bar.segs[0].track.getBoundingClientRect();
    var lastTrack = bar.segs[bar.segs.length - 1].track.getBoundingClientRect();
    var figRect = figure.getBoundingClientRect();
    var box = tip.getBoundingClientRect();
    var centerX = hit.left + hit.width / 2;
    var left = clamp(centerX - box.width / 2, firstTrack.left, lastTrack.right - box.width);
    tip.style.left = (left - figRect.left) + 'px';
    tip.style.top = (hit.top - 10 - box.height - figRect.top) + 'px';
    tip.style.setProperty('--arrow-x', (centerX - left) + 'px');
  }

  function hideTip() {
    tip.hidden = true;
    tipIndex = -1;
  }

  window.addEventListener('resize', function () {
    if (tipIndex >= 0) {
      placeTip(tipIndex);
    }
  });

  bar.segs.forEach(function (seg, index) {
    seg.hit.addEventListener('pointerenter', function () {
      seg.group.classList.add('is-hover');
      showTip(index);
    });
    seg.hit.addEventListener('pointerleave', function () {
      seg.group.classList.remove('is-hover');
      hideTip();
    });
    seg.hit.addEventListener('focus', function () {
      seg.group.classList.add('is-hover');
      showTip(index);
    });
    seg.hit.addEventListener('blur', function () {
      seg.group.classList.remove('is-hover');
      hideTip();
    });
  });

  global.LoadPage = {
    play: play,
    pause: pause,
    replay: replay,
    seek: seek,
    state: function () {
      return state;
    },
    totalMs: total
  };

  sync();
  play();
})(window);
