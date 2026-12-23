/*
 * pauseframe.js —— 手写。
 * 冻结帧控制器：把环形与四段填充共五条 Web Animations API 动画当成一条时间轴，
 * 播放、暂停、重播、定位都作用在全部动画上；读数（百分比、累计时长、当前阶段）
 * 每一帧从动画的 currentTime 取值，暂停后停在当前帧不动。
 * 悬停阶段段时在下方弹出提示框，写阶段名与中位耗时。
 */
(function (global) {
  'use strict';

  var data = global.LOAD_STAGES;
  var stages = data.stages;
  var total = data.totalMs;

  var root = document.getElementById('loader');
  var figure = document.getElementById('figure');
  var tip = document.getElementById('tip');
  var statusEl = document.getElementById('status');
  var btnPlay = document.getElementById('btn-play');
  var btnPause = document.getElementById('btn-pause');
  var btnReplay = document.getElementById('btn-replay');

  var ring = global.RingLoader.create(document.getElementById('ring-layer'));
  var bar = global.StageBar.create(document.getElementById('bar-layer'), stages, total);
  var anims = [ring.anim].concat(bar.anims);

  var STATE_TEXT = { playing: '播放中', paused: '已暂停', finished: '已完成' };
  var state = 'paused';
  var rafId = 0;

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
    bar.setElapsed(Math.round(t), total);
    bar.setActive(done ? -1 : index);
  }

  function renderState() {
    root.setAttribute('data-state', state);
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
    // 先读出点击这一刻的时间，再把五条动画都钉在这个时间上：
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

  // —— 悬停提示框 ——
  var tipIndex = -1;

  function showTip(index) {
    var stage = stages[index];
    tip.textContent = '';
    var main = document.createElement('div');
    main.className = 'tip-main';
    main.textContent = stage.label + ' · 中位 ' + stage.medianMs + ' ms';
    var sub = document.createElement('div');
    sub.className = 'tip-sub';
    sub.textContent = '采样 ' + stage.samplesMs.length + ' 次：' + stage.samplesMs.join(' / ') + ' ms';
    tip.appendChild(main);
    tip.appendChild(sub);
    tip.hidden = false;
    tipIndex = index;
    placeTip(index);
  }

  function placeTip(index) {
    var hit = bar.segs[index].hit.getBoundingClientRect();
    var firstTrack = bar.segs[0].track.getBoundingClientRect();
    var lastTrack = bar.segs[bar.segs.length - 1].track.getBoundingClientRect();
    var figRect = figure.getBoundingClientRect();
    var width = tip.getBoundingClientRect().width;
    var centerX = hit.left + hit.width / 2;
    var left = clamp(centerX - width / 2, firstTrack.left, lastTrack.right - width);
    tip.style.left = (left - figRect.left) + 'px';
    tip.style.top = (hit.bottom + 8 - figRect.top) + 'px';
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
