import { createReviewTools } from './editor-review.js';
import { icon } from './icons.js';

const iconNames = {
  back: 'chevron-left',
  left: 'chevron-left',
  right: 'chevron-right',
  board: 'workflow',
  export: 'upload',
  trash: 'trash-2',
  clip: 'film',
  photo: 'image',
  spark: 'sparkles',
  notes: 'notebook-pen',
  clock: 'clock-3',
  sound: 'audio-lines',
  frame: 'scan-line',
  sliders: 'sliders-horizontal',
};
const symbols = {
  down: '<path d="m6 9 6 6 6-6"/>',
  pause: '<path d="M8 5v14M16 5v14"/>',
  cloud: '<path d="M6 17a5 5 0 0 1-1-10 6.5 6.5 0 0 1 12-1 5.5 5.5 0 0 1 1 11"/><path d="m8 15 3 3 5-6"/>',
  minus: '<path d="M5 12h14"/>',
  fit: '<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/>',
  link: '<path d="m10 13 4-4m-6 6-1 1a3 3 0 0 1-4-4l4-4a3 3 0 0 1 4 0m2 0 1-1a3 3 0 0 1 4 4l-4 4a3 3 0 0 1-4 0"/>',
  history: '<path d="M4 10a8 8 0 1 1 0 5M3 5v6h6M12 7v5l3 2"/>',
  undo: '<path d="m8 5-5 5 5 5M4 10h9a6 6 0 0 1 6 6v2"/>',
  redo: '<path d="m16 5 5 5-5 5m4-5h-9a6 6 0 0 0-6 6v2"/>',
  hand: '<path d="M6 11V7a1.5 1.5 0 0 1 3 0v4-7a1.5 1.5 0 0 1 3 0v7-8a1.5 1.5 0 0 1 3 0v8-6a1.5 1.5 0 0 1 3 0v7l1-2a1.5 1.5 0 0 1 3 1l-3 7a7 7 0 0 1-11 2l-5-6a1.5 1.5 0 0 1 2-2l3 2"/>',
  cursor: '<path d="m4 3 14 9-7 1-3 7z"/>',
  up: '<path d="m6 14 6-6 6 6"/>',
  alert: '<path d="m12 3 10 18H2zM12 9v5m0 3h.01"/>',
};
function ic(name, size = 17) {
  if (!symbols[name]) return icon(iconNames[name] || name, size);
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${symbols[name]}</svg>`;
}
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const key = (value) => encodeURIComponent(value);
const uid = () =>
  globalThis.crypto?.randomUUID?.() ||
  'shot-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
const clamp = (n, min, max) => Math.min(max, Math.max(min, n));
const sec = (value) => Math.round((Number(value) || 0) * 10) / 10;
const timecode = (value) => {
  const n = Math.floor(Math.max(0, Number(value) || 0));
  return String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0');
};
const indexLabel = (i) => String(i + 1).padStart(2, '0');
const iconButton = (act, title, icon, extra = '') =>
  `<button type="button" class="fh-icon" data-ed="${act}" aria-label="${esc(title)}" title="${esc(title)}" ${extra}>${ic(icon)}</button>`;
const safeURL = (url) => {
  if (!url) return '';
  try {
    const parsed = new URL(url, location.href);
    return parsed.origin === location.origin && ['http:', 'https:'].includes(parsed.protocol)
      ? parsed.href
      : '';
  } catch {
    return '';
  }
};
const clone = (data) => JSON.parse(JSON.stringify(data));
const NODE_W = 224,
  NODE_H = 183;
const defaultPoint = (i) => ({ x: (i % 3) * 292, y: Math.floor(i / 3) * 240 });
const durationOf = (shot) => Math.max(0.1, Number(shot.duration) || 1);
const totalTime = (shots) => shots.reduce((sum, s) => sum + durationOf(s), 0);

export async function openEditor(initialProject, host, api, actions = {}) {
  if (!document.querySelector('link[data-framehouse-editor]')) {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = new URL('./editor.css', import.meta.url).href;
    css.dataset.framehouseEditor = 'true';
    document.head.append(css);
  }
  const root = document.createElement('section');
  root.className = 'fh-ed';
  host.replaceChildren(root);
  const $ = (selector) => root.querySelector(selector);
  let p = clone(initialProject);
  const endpoint = '/api/projects/' + key(p.id);
  let assets = [],
    skillList = [],
    selected = p.shots?.[0]?.id || '',
    mode = 'board',
    panel = 'shot';
  let scale = 1,
    px = 45,
    py = 48,
    hand = false,
    connecting = '',
    dragging = false,
    suppressClick = false;
  let dirty = 0,
    stored = 0,
    saving = null,
    saveTimer,
    saveError = '',
    alive = true,
    busy = false;
  let undoStack = [],
    redoStack = [],
    localHistoryKey = '',
    modal = null,
    previewStop,
    jobTimer;
  let historyRows = [],
    skillResult = null,
    lastJob = null,
    timelineExpanded = true,
    mobilePanel = false;
  let dragShot = '',
    selectedSkill = '',
    exportRunning = false,
    resizeObserver,
    stageCleanup;
  const disposeController = new AbortController(),
    signal = disposeController.signal;
  const toast = (str) => {
    if (actions.toast) actions.toast(String(str));
    else {
      const note = $('.fh-toast');
      note.textContent = String(str);
      note.hidden = false;
      setTimeout(() => {
        note.hidden = true;
      }, 3000);
    }
  };
  const shot = () => p.shots.find((s) => s.id === selected);
  const assetOf = (s) => assets.find((a) => a.id === s?.assetId);
  const point = (s, i) => {
    const fallback = defaultPoint(i),
      x = Number(s.x),
      y = Number(s.y);
    return {
      x: s.x != null && Number.isFinite(x) ? x : fallback.x,
      y: s.y != null && Number.isFinite(y) ? y : fallback.y,
    };
  };
  function defaults() {
    if (!Array.isArray(p.shots)) p.shots = [];
    if (!Array.isArray(p.edges)) p.edges = [];
    if (!Array.isArray(p.steps)) p.steps = [];
    p.shots.forEach((s) => {
      if (!s.id) s.id = uid();
    });
    if (!shot()) selected = p.shots[0]?.id || '';
  }
  defaults();
  const record = () => {
    const snapshot = JSON.stringify(p);
    if (undoStack.at(-1) !== snapshot) undoStack.push(snapshot);
    if (undoStack.length > 32) undoStack.shift();
    redoStack = [];
  };
  function updatedStatus() {
    if (!alive) return;
    const b = $('[data-ed="save"]');
    if (!b) return;
    b.classList.toggle('issue', !!saveError);
    b.innerHTML =
      ic(saveError ? 'alert' : 'cloud', 16) +
      '<span>' +
      (saveError ? '保存失败' : saving ? '保存中' : dirty !== stored ? '等待保存' : '已保存') +
      '</span>';
    b.title = saveError || '保存项目';
    b.setAttribute('aria-label', b.title);
    root.querySelectorAll('[data-ed="undo"]').forEach((el) => (el.disabled = !undoStack.length || busy));
    root.querySelectorAll('[data-ed="redo"]').forEach((el) => (el.disabled = !redoStack.length || busy));
  }
  function mark() {
    dirty++;
    saveError = '';
    clearTimeout(saveTimer);
    updatedStatus();
    saveTimer = setTimeout(() => {
      flush().catch(() => {});
    }, 650);
  }
  async function flush() {
    clearTimeout(saveTimer);
    if (saving) return saving;
    if (dirty === stored) return;
    saving = (async () => {
      while (dirty !== stored) {
        const version = dirty,
          body = clone(p);
        const response = await api(endpoint, { method: 'PUT', body });
        if (response.revision == null) throw new Error('保存响应缺少项目版本。');
        p.revision = response.revision;
        stored = version;
      }
      saveError = '';
    })();
    updatedStatus();
    try {
      await saving;
    } catch (e) {
      saveError = e.message || '保存失败';
      throw e;
    } finally {
      saving = null;
      updatedStatus();
    }
  }
  function applyHistory(reverse) {
    const source = reverse ? redoStack : undoStack,
      dest = reverse ? undoStack : redoStack;
    if (!source.length || busy) return;
    const revision = p.revision;
    dest.push(JSON.stringify(p));
    p = JSON.parse(source.pop());
    p.revision = revision;
    defaults();
    localHistoryKey = '';
    mark();
    paint();
  }
  function mutate(fn) {
    if (busy) return;
    record();
    localHistoryKey = '';
    fn();
    defaults();
    mark();
    paint();
  }
  function media(s, variant = 'card') {
    const asset = assetOf(s),
      image = safeURL(asset?.thumbnail || (asset?.type === 'image' ? asset.url : ''));
    if (image)
      return `<img draggable="false" src="${esc(image)}" alt="" loading="${variant === 'card' ? 'eager' : 'lazy'}">`;
    if (asset?.type === 'video' && safeURL(asset.url))
      return `<video muted playsinline preload="metadata" src="${esc(safeURL(asset.url))}#t=${sec(s.trimStart)}"></video>`;
    return `<span class="fh-slate" aria-label="${asset?.type === 'audio' ? '音频素材' : '待绑定画面'}">${ic(asset?.type === 'audio' ? 'sound' : 'frame', variant === 'card' ? 28 : 18)}</span>`;
  }
  function buildShell() {
    root.innerHTML = `<header class="fh-top"><div class="fh-ident">
      ${iconButton('home', '返回项目', 'back')}${actions.directorSession && actions.goDirector ? '<button type="button" class="fh-simple fh-return-director" data-ed="return-director" aria-label="返回导演会话" title="返回导演会话">' + ic('spark', 15) + '<span>导演会话</span></button>' : ''}<div class="fh-idiv"></div><div class="fh-project-label"><button type="button" data-ed="brief" class="fh-project-title"></button><span class="fh-meta"></span></div>
      </div><div class="fh-toptools"><button class="fh-status" data-ed="save"></button><button class="fh-simple fh-versions-button" data-ed="versions" aria-label="版本历史" title="版本历史">${ic('history', 16)}<span>版本</span></button>
      <div class="fh-undogrp">${iconButton('undo', '撤销', 'undo')}${iconButton('redo', '重做', 'redo')}</div>
      <button class="fh-btn" data-ed="preview">${ic('play', 14)}<span>预览</span></button><button class="fh-btn primary" data-ed="export">${ic('export', 15)}<span>导出</span></button></div></header>
      <div class="fh-work"><section class="fh-assembly">
      <div class="fh-workbar"><div class="fh-segment"><button data-ed="board">${ic('board', 16)}画布</button><button data-ed="list">${ic('list', 16)}分镜表</button></div>
      <div class="fh-workactions"><button data-ed="brief" class="fh-simple">${ic('notes', 15)}<span>创作简报</span></button><button data-ed="add" class="fh-simple">${ic('plus', 16)}<span>添加镜头</span></button>
      <button data-ed="mobile-panel" class="fh-icon fh-mobile-only" aria-label="打开检查器">${ic('sliders')}</button></div></div>
      <div class="fh-stage" aria-label="分镜无限画布"><div class="fh-world"><svg class="fh-edges" aria-hidden="true"></svg><div class="fh-nodegroup"></div></div><div class="fh-empty"></div>
      <div class="fh-canvas-tools">${iconButton('pointer', '选择和移动镜头', 'cursor')}${iconButton('hand', '平移画布', 'hand')}<i></i>${iconButton('minus', '缩小', 'minus')}<button data-ed="fit" class="fh-zoom"></button>${iconButton('plus', '放大', 'plus')}<i></i>${iconButton('fit', '适应画布', 'fit')}</div>
      <div class="fh-connectbar" hidden></div></div><div class="fh-list" hidden></div>
      <section class="fh-timeline"><div class="fh-tl-head"><div class="fh-tl-heading">${ic('clip', 16)}<strong>时间线</strong><span class="fh-time-total"></span></div><div class="fh-tl-hint"><span>拖动可调整剪辑顺序</span><div class="fh-mobile-undo">${iconButton('undo', '撤销', 'undo')}${iconButton('redo', '重做', 'redo')}</div>${iconButton('fold', '收起或展开时间线', 'down')}</div></div><div class="fh-tl-items"></div></section>
      </section><aside class="fh-side"><div class="fh-side-tabs"><button data-ed="shot-panel">${ic('sliders', 15)}检查器</button><button data-ed="director-panel">${ic('spark', 15)}导演助手</button><button data-ed="mobile-close" class="fh-icon fh-mobile-only" aria-label="关闭检查器">${ic('x', 15)}</button></div><div class="fh-side-body"></div></aside></div>
      <div class="fh-toast" role="status" hidden></div>`;
  }
  function paintHeader() {
    $('.fh-project-title').innerHTML = esc(p.title || '未命名项目') + ic('down', 12);
    $('.fh-meta').textContent =
      `${p.ratio || '16:9'}　/　${p.shots.length} 个镜头　/　${sec(totalTime(p.shots))} 秒`;
    $('[data-ed="preview"]').disabled = !p.shots.length;
    updatedStatus();
  }
  function paint() {
    if (!alive) return;
    paintHeader();
    paintWorkspace();
    paintPanel();
  }
  function choose(id, showPanel = false) {
    if (!p.shots.some((s) => s.id === id)) return;
    selected = id;
    panel = 'shot';
    if (showPanel && matchMedia('(max-width: 820px)').matches) mobilePanel = true;
    root
      .querySelectorAll('[data-shot]')
      .forEach((el) => el.classList.toggle('is-picked', el.dataset.shot === id));
    paintPanel();
  }
  function paintWorkspace() {
    const board = mode === 'board';
    $('.fh-stage').hidden = !board;
    $('.fh-list').hidden = board;
    $('[data-ed="board"]').classList.toggle('is-active', board);
    $('[data-ed="list"]').classList.toggle('is-active', !board);
    $('.fh-stage').classList.toggle('hand-mode', hand);
    $('[data-ed="pointer"]').classList.toggle('is-active', !hand);
    $('[data-ed="hand"]').classList.toggle('is-active', hand);
    $('.fh-empty').innerHTML = p.shots.length
      ? ''
      : `<div class="fh-blank"><span>${ic('board', 30)}</span><h3>开始第一组分镜</h3><div><button class="fh-btn primary" data-ed="brief">从简报生成</button><button class="fh-btn" data-ed="add">手动添加</button></div></div>`;
    $('.fh-nodegroup').innerHTML = p.shots
      .map((s, i) => {
        const pos = point(s, i);
        return `<article class="fh-node ${selected === s.id ? 'is-picked' : ''}" data-shot="${esc(s.id)}" tabindex="0" style="left:${pos.x}px;top:${pos.y}px">
      <div class="fh-nodehead"><span class="fh-lens-dot"></span><span>SHOT / ${indexLabel(i)}</span><span class="fh-dur">${sec(s.duration)}s</span></div>
      <div class="fh-frame" style="--hue:${(i * 53 + 183) % 360}">${media(s)}</div><div class="fh-nodefoot"><strong>${esc(s.title || '未命名镜头')}</strong><span>${esc(s.camera || '未设运镜')}</span></div>
      <button class="fh-port in" data-ed="link-in" data-id="${esc(s.id)}" title="连接到此镜头" aria-label="连接到镜头 ${i + 1}"></button>
      <button class="fh-port out" data-ed="link-out" data-id="${esc(s.id)}" title="从此镜头连线" aria-label="从镜头 ${i + 1} 连线"></button></article>`;
      })
      .join('');
    paintLines();
    setTransform();
    paintLinkMessage();
    if (!board) paintList();
    paintTimeline();
  }
  function paintLines() {
    const edges = $('.fh-edges'),
      indices = new Map(p.shots.map((s, i) => [s.id, i]));
    edges.innerHTML = p.edges
      .map((e) => {
        if (!indices.has(e.from) || !indices.has(e.to)) return '';
        const i = indices.get(e.from),
          j = indices.get(e.to),
          a = point(p.shots[i], i),
          b = point(p.shots[j], j);
        const x1 = a.x + NODE_W,
          x2 = b.x,
          y1 = a.y + NODE_H / 2,
          y2 = b.y + NODE_H / 2,
          dx = Math.max(45, Math.abs(x2 - x1) * 0.34);
        return `<path d="M${x1} ${y1} C${x1 + dx} ${y1},${x2 - dx} ${y2},${x2} ${y2}"/>`;
      })
      .join('');
  }
  function paintLinkMessage() {
    const bar = $('.fh-connectbar');
    bar.hidden = !connecting;
    if (connecting) bar.innerHTML = `选择目标镜头完成连接 ${iconButton('unlink-mode', '取消连线', 'x')}`;
    root
      .querySelectorAll('.fh-node')
      .forEach((n) => n.classList.toggle('link-source', n.dataset.shot === connecting));
  }
  function setTransform() {
    $('.fh-world').style.transform = `translate(${px}px,${py}px) scale(${scale})`;
    $('.fh-zoom').textContent = Math.round(scale * 100) + '%';
    const stage = $('.fh-stage');
    stage.style.backgroundSize = `${Math.max(12, 23 * scale)}px ${Math.max(12, 23 * scale)}px`;
    stage.style.backgroundPosition = `${px}px ${py}px`;
  }
  function fit() {
    const stage = $('.fh-stage'),
      w = stage.clientWidth,
      h = stage.clientHeight;
    if (!w || !h) return;
    if (!p.shots.length) {
      scale = 1;
      px = 35;
      py = 40;
      setTransform();
      return;
    }
    const points = p.shots.map(point),
      x = Math.min(...points.map((v) => v.x)),
      y = Math.min(...points.map((v) => v.y)),
      maxX = Math.max(...points.map((v) => v.x)) + NODE_W,
      maxY = Math.max(...points.map((v) => v.y)) + NODE_H;
    scale = clamp(Math.min((w - 62) / (maxX - x), (h - 94) / (maxY - y), 1.16), 0.12, 1.5);
    px = (w - (maxX - x) * scale) / 2 - x * scale;
    py = (h - 40 - (maxY - y) * scale) / 2 - y * scale;
    setTransform();
  }
  function firstView() {
    fit();
    const s = shot(),
      stage = $('.fh-stage');
    if (!s || !stage.clientHeight || stage.clientWidth > 550 || scale >= 0.82) return;
    scale = 0.82;
    const pos = point(s, p.shots.indexOf(s));
    px = stage.clientWidth / 2 - (pos.x + NODE_W / 2) * scale;
    py = (stage.clientHeight - 40) / 2 - (pos.y + NODE_H / 2) * scale;
    setTransform();
  }
  function zoom(factor, cx, cy) {
    const stage = $('.fh-stage');
    cx ??= stage.clientWidth / 2;
    cy ??= stage.clientHeight / 2;
    const next = clamp(scale * factor, 0.12, 2.4),
      ratio = next / scale;
    px = cx - (cx - px) * ratio;
    py = cy - (cy - py) * ratio;
    scale = next;
    setTransform();
  }
  function paintList() {
    $('.fh-list').innerHTML = p.shots.length
      ? `<div class="fh-list-h"><h3>分镜表</h3><span>${p.shots.length} 个镜头</span></div>` +
        p.shots
          .map(
            (s, i) =>
              `<div class="fh-listrow ${selected === s.id ? 'is-picked' : ''}" data-shot="${esc(s.id)}" draggable="true" tabindex="0"><span class="fh-order">${indexLabel(i)}</span><div class="fh-listthumb">${media(s, 'small')}</div><div class="fh-listcopy"><strong>${esc(s.title || '未命名镜头')}</strong><span>${esc(s.description || s.camera || '补充镜头描述')}</span></div><span class="fh-listdur">${sec(s.duration)}s</span><div class="fh-reorder">${iconButton('earlier', '上移此镜头', 'up', i ? '' : 'disabled')}${iconButton('later', '下移此镜头', 'down', i === p.shots.length - 1 ? 'disabled' : '')}</div></div>`,
          )
          .join('')
      : '<div class="fh-blank"><h3>还没有镜头</h3><button class="fh-btn" data-ed="add">添加镜头</button></div>';
  }
  function paintTimeline() {
    $('.fh-time-total').textContent = timecode(totalTime(p.shots));
    const lane = $('.fh-tl-items');
    lane.hidden = !timelineExpanded;
    const mean = totalTime(p.shots) / (p.shots.length || 1);
    $('.fh-timeline').classList.toggle('collapsed', !timelineExpanded);
    let t = 0;
    lane.innerHTML =
      p.shots
        .map((s, i) => {
          const start = t;
          t += durationOf(s);
          return `<button class="fh-tile ${selected === s.id ? 'is-picked' : ''}" style="width:${Math.round(clamp((135 * durationOf(s)) / mean, 110, 185))}px" draggable="true" data-shot="${esc(s.id)}" aria-label="选择镜头 ${i + 1} ${esc(s.title)}"><span class="fh-tictime">${timecode(start)}</span><span class="fh-tileclip"><span class="fh-tilepic">${media(s, 'small')}</span><span class="fh-tilelabel"><b>${indexLabel(i)}　${esc(s.title || '镜头')}</b><small>${sec(s.duration)} 秒</small></span></span></button>`;
        })
        .join('') +
      '<button data-ed="add" class="fh-tl-add" aria-label="向时间线添加镜头">' +
      ic('plus') +
      '</button>';
  }
  let capabilities = {};
  function field(label, prop, val, type = 'text', extra = '') {
    const common = `data-field="${prop}" ${extra}`;
    return `<label class="fh-field"><span>${label}</span>${type === 'textarea' ? `<textarea rows="3" ${common}>${esc(val)}</textarea>` : `<input type="${type}" ${common} value="${esc(val)}">`}</label>`;
  }
  function paintPanel() {
    const body = $('.fh-side-body'),
      before = body.scrollTop;
    $('.fh-side').classList.toggle('mobile-open', mobilePanel);
    $('[data-ed="shot-panel"]').classList.toggle('is-active', panel === 'shot');
    $('[data-ed="director-panel"]').classList.toggle('is-active', panel === 'director');
    if (panel === 'director') {
      const steps = [
        ...p.steps,
        ...historyRows
          .filter((r) => r.skillId !== 'plan')
          .slice()
          .reverse()
          .map((r) => ({ role: r.title, output: r.text, runId: r.id })),
      ].slice(-20);
      body.innerHTML = `<section class="fh-panelpart"><div class="fh-emblem">${ic('spark', 22)}</div><h2>项目导演</h2><p class="fh-muted">${esc(p.brief || '从创作简报开始，指定题材、画面风格和时长。')}</p><button class="fh-btn primary stretch" data-ed="brief">${ic('notes', 15)}编排创作简报</button><button class="fh-btn stretch fh-revise" data-ed="proposals" ${p.shots.length ? '' : 'disabled'}>${ic('notes', 15)}按要求改稿</button></section>
      <section class="fh-panelpart"><div class="fh-part-title"><h3>创作技能</h3>${ic('layers', 16)}</div><button class="fh-skill-open" data-ed="skills"><span>运行项目技能</span>${ic('right', 14)}</button>${skillResult ? `<h4>${esc(skillResult.title)}</h4><pre class="fh-result">${esc(skillResult.text)}</pre>` : ''}</section>
      <section class="fh-panelpart"><div class="fh-part-title"><h3>运行记录</h3>${ic('history', 15)}</div>${steps.length ? `<ol class="fh-log">${steps.map((st) => `<li><b>${esc(st.role || st.title || '项目任务')}</b><p ${st.runId ? 'class="fh-log-preview"' : ''}>${esc(st.output || st.text || '')}</p>${st.runId ? `<button class="fh-history-link" data-ed="open-run" data-id="${esc(st.runId)}">查看产出</button>` : ''}</li>`).join('')}</ol>` : '<p class="fh-muted">生成分镜后会显示各阶段的产出。</p>'}</section>`;
    } else {
      const s = shot();
      if (!s) {
        body.innerHTML =
          '<section class="fh-panelpart"><h2>镜头检查器</h2><p class="fh-muted">添加镜头即可编辑画面、时长和台词。</p><button data-ed="add" class="fh-btn">' +
          ic('plus') +
          '添加镜头</button></section>';
        return;
      }
      const i = p.shots.indexOf(s),
        a = assetOf(s),
        linked = p.edges.filter((e) => e.from === s.id || e.to === s.id);
      body.innerHTML = `<section class="fh-panelpart"><div class="fh-over">SHOT　/　${indexLabel(i)}<div>${iconButton('duplicate', '复制镜头', 'copy')}${iconButton('delete', '删除镜头', 'trash')}</div></div>
        ${field('镜头名称', 'title', s.title, 'text', 'maxlength="120"')}<div class="fh-pair">${field('时长（秒）', 'duration', s.duration, 'number', 'min="0.1" max="600" step="any"')}${field('摄影 / 运镜', 'camera', s.camera, 'text', 'placeholder="如：缓慢推近"')}</div>
        ${field('画面描述', 'description', s.description, 'textarea', 'placeholder="镜头里发生了什么？"')}
        </section><section class="fh-panelpart"><div class="fh-part-title"><h3>画面素材</h3>${ic('photo', 16)}</div>
        ${a ? `<div class="fh-binding"><span class="fh-boundthumb">${media(s, 'small')}</span><b>${esc(a.name)}</b>${iconButton('unbind', '解除素材绑定', 'x')}</div>` : ''}
        <button class="fh-btn stretch" data-ed="bind">${ic('layers', 15)}${a ? '更换素材' : '绑定项目素材'}</button>
        ${a?.type === 'video' ? field('素材入点（秒）', 'trimStart', s.trimStart || 0, 'number', `min="0" step="0.1" max="${a.duration ? Math.max(0, a.duration - 0.1) : 86400}"`) : ''}
        <button class="fh-simple fh-fill" data-ed="stage">${ic('frame', 15)}3D 机位预演</button>
        <button class="fh-simple fh-fill" data-ed="motion-card">${ic('clip', 15)}制作动态字卡</button>
        <button class="fh-simple fh-fill" data-ed="generate-image" ${capabilities.image ? '' : 'disabled'}>${ic('spark', 15)}用提示词生成画面</button>
        ${!capabilities.image ? '<button class="fh-text" data-ed="settings">查看图像模型配置</button>' : ''}
        </section><section class="fh-panelpart"><div class="fh-part-title"><h3>生成与声音</h3>${ic('sound', 16)}</div>
        ${field('画面提示词', 'prompt', s.prompt, 'textarea', 'placeholder="主体、镜头语言、灯光、画面约束"')}
        ${field('旁白 / 台词', 'voiceover', s.voiceover, 'textarea', 'placeholder="将随字幕一起导出"')}
        </section><section class="fh-panelpart"><div class="fh-part-title"><h3>镜头连接</h3>${ic('link', 16)}</div>
        ${linked
          .map((e) => {
            const other = p.shots.find((st) => st.id === (e.from === s.id ? e.to : e.from));
            return `<div class="fh-edgeitem"><span>${e.from === s.id ? '→' : '←'}　${esc(other?.title || '镜头')}</span>${iconButton('remove-edge', '解除连接', 'x', `data-from="${esc(e.from)}" data-to="${esc(e.to)}"`)}</div>`;
          })
          .join('')}
        <button class="fh-simple" data-ed="start-link">${ic('plus', 14)}连接其他镜头</button></section>`;
    }
    body.scrollTop = before;
  }
  function showModal(title, content, kind = '') {
    closeModal();
    const d = document.createElement('dialog');
    d.className = 'fh-dialog ' + kind;
    d.setAttribute('aria-label', title);
    d.innerHTML = `<div class="fh-dlghead"><h2>${esc(title)}</h2>${iconButton('close-modal', '关闭窗口', 'x')}</div><div class="fh-dlgbody">${content}</div>`;
    root.append(d);
    d.addEventListener('cancel', (e) => {
      e.preventDefault();
      if (!busy) closeModal();
    });
    d.addEventListener('click', (e) => {
      if (e.target === d && !busy) {
        const r = d.getBoundingClientRect();
        if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
          closeModal();
      }
    });
    modal = d;
    d.showModal();
    return d;
  }
  function closeModal() {
    if (stageCleanup) {
      const stop = stageCleanup;
      stageCleanup = null;
      stop();
    }
    if (previewStop) {
      previewStop();
      previewStop = null;
    }
    if (modal) {
      if (modal.open) modal.close();
      modal.remove();
      modal = null;
    }
  }
  function inlineError(msg) {
    const node = modal?.querySelector('.fh-msg');
    if (node) {
      node.hidden = false;
      node.className = 'fh-msg issue';
      node.textContent = String(msg);
    } else toast(msg);
  }
  function briefDialog() {
    const audio = assets.filter((a) => a.type === 'audio');
    const d = showModal(
      '创作简报',
      `<form class="fh-form" data-form="brief">
      <label class="fh-field"><span>项目名称</span><input name="title" value="${esc(p.title)}" required maxlength="100"></label>
      <label class="fh-field"><span>故事 / 创作目标</span><textarea name="brief" rows="4" placeholder="描述人物、场景、情绪与结尾" maxlength="12000">${esc(p.brief)}</textarea></label>
      <label class="fh-field"><span>视觉风格</span><input name="style" maxlength="100" value="${esc(p.style)}" placeholder="例如：自然光、低饱和、35mm 胶片"></label>
      <div class="fh-formgrid"><label class="fh-field"><span>画幅</span><select name="ratio">${['16:9', '9:16', '1:1', '4:3', '2.39:1', '2.35:1'].map((r) => `<option ${r === p.ratio ? 'selected' : ''}>${r}</option>`).join('')}</select></label>
      <label class="fh-field"><span>镜头数</span><input type="number" name="count" min="1" max="64" step="1" value="${clamp(Number(p.count) || p.shots.length || 4, 1, 64)}" required></label>
      <label class="fh-field"><span>总时长（秒）</span><input type="number" name="duration" min="1" max="3600" step="1" value="${clamp(Math.round(Number(p.duration) || totalTime(p.shots) || 24), 1, 3600)}" required></label></div>
      <div class="fh-engine-line"><label class="fh-field"><span>导演引擎</span><select name="provider">
      <option value="local">本地编排 · 规则驱动</option><option value="model" ${capabilities.model ? '' : 'disabled'} ${capabilities.model && capabilities.localModel?.selected && capabilities.localModel?.active ? 'selected' : ''}>${capabilities.localModel?.selected && capabilities.localModel?.active ? '本机模型导演' : '模型导演'}${capabilities.model ? '' : ' · 尚未配置'}</option>
      <option value="crew" ${capabilities.model ? '' : 'disabled'}>规划师 → 分镜导演 · 两阶段</option></select></label>
      ${capabilities.localModel?.installed && !(capabilities.localModel.selected && capabilities.localModel.active) ? `<button class="fh-btn" type="button" data-enable-model>${ic('cpu', 14)}启用本机导演</button>` : ''}
      </div>
      <label class="fh-field"><span>项目配乐</span><select name="audioAssetId"><option value="">无配乐</option>${audio.map((a) => `<option value="${esc(a.id)}" ${a.id === p.audioAssetId ? 'selected' : ''}>${esc(a.name)}</option>`).join('')}</select></label>
      ${p.shots.length ? '<label class="fh-check"><input type="checkbox" name="replace">生成时替换现有 ' + p.shots.length + ' 个镜头和连接</label>' : ''}
      <p class="fh-msg" role="status" hidden></p><footer class="fh-dlgfoot"><button class="fh-btn" type="submit" name="action" value="save">保存简报</button><button class="fh-btn primary" type="submit" name="action" value="plan">${ic('spark', 16)}生成分镜</button></footer></form>`,
    );
    d.querySelector('[name="brief"]').focus();
    const enable = d.querySelector('[data-enable-model]');
    if (enable)
      enable.onclick = async () => {
        if (busy) return;
        busy = true;
        updatedStatus();
        enable.disabled = true;
        enable.textContent = '正在启动…';
        const form = d.querySelector('form'),
          engine = form.elements.provider;
        form.querySelectorAll('button[type="submit"]').forEach((button) => (button.disabled = true));
        try {
          const status = await api('/api/local-model', { method: 'POST', body: { action: 'start' } });
          capabilities = status;
          if (!status.model || !status.localModel?.active || !status.localModel?.selected)
            throw Error('本机导演尚未就绪，请重试。');
          engine.querySelector('[value="model"]').disabled = false;
          engine.querySelector('[value="model"]').textContent = '本机模型导演';
          engine.querySelector('[value="crew"]').disabled = false;
          engine.value = 'model';
          enable.remove();
          const msg = form.querySelector('.fh-msg');
          msg.hidden = false;
          msg.className = 'fh-msg';
          msg.textContent = '本机导演已就绪。';
        } catch (e) {
          enable.disabled = false;
          enable.textContent = '重试启用本机导演';
          inlineError(e.message);
        } finally {
          busy = false;
          updatedStatus();
          form.querySelectorAll('button[type="submit"]').forEach((button) => (button.disabled = false));
        }
      };
  }
  async function submitBrief(form, generate) {
    if (busy) return;
    const f = new FormData(form),
      brief = String(f.get('brief') || '').trim(),
      count = Number(f.get('count')),
      duration = Number(f.get('duration'));
    if (generate && !brief) {
      inlineError('写下创作简报，再生成分镜。');
      form.elements.brief.focus();
      return;
    }
    if (generate && p.shots.length && !f.get('replace')) {
      inlineError('请勾选替换现有镜头，或先导出项目备份。');
      return;
    }
    if (generate && duration < count * 0.1) {
      inlineError('每个镜头至少需要 0.1 秒，请增加时长或减少镜头数。');
      return;
    }
    record();
    p.title = String(f.get('title')).trim() || '未命名项目';
    p.brief = brief;
    p.style = String(f.get('style')).trim();
    p.ratio = String(f.get('ratio'));
    p.count = count;
    p.duration = duration;
    p.audioAssetId = String(f.get('audioAssetId') || '');
    mark();
    busy = true;
    form.inert = true;
    const msg = form.querySelector('.fh-msg');
    msg.hidden = false;
    msg.className = 'fh-msg';
    msg.textContent = generate ? '导演正在编排分镜…' : '正在保存…';
    try {
      await flush();
      if (generate) {
        const next = await api(endpoint + '/plan', {
          method: 'POST',
          body: {
            brief,
            count,
            duration,
            style: p.style,
            provider: String(f.get('provider')),
            revision: p.revision,
          },
        });
        p = clone(next);
        defaults();
        selected = p.shots[0]?.id || '';
        panel = 'director';
        connecting = '';
        skillResult = null;
      }
      closeModal();
      paint();
      if (generate) requestAnimationFrame(fit);
      toast(generate ? '分镜已生成' : '简报已保存');
    } catch (e) {
      inlineError(e.message);
    } finally {
      busy = false;
      form.inert = false;
      updatedStatus();
    }
  }
  async function assetDialog() {
    const d = showModal(
      '绑定画面素材',
      `<div class="fh-assetactions"><label class="fh-btn">${ic('upload', 15)}导入素材<input type="file" accept="image/*,video/*" data-upload hidden></label></div><div class="fh-assetgrid"></div><p class="fh-msg" role="status" hidden></p>`,
    );
    const grid = d.querySelector('.fh-assetgrid');
    async function load() {
      grid.textContent = '加载素材…';
      try {
        assets = await api('/api/assets');
        if (modal !== d) return;
        const candidates = assets.filter((a) => ['video', 'image'].includes(a.type));
        grid.innerHTML =
          candidates
            .map(
              (a) =>
                `<button class="fh-assetcard" data-ed="pick-asset" data-id="${esc(a.id)}"><span>${media({ assetId: a.id }, 'small')}</span><strong>${esc(a.name)}</strong><small>${a.type === 'video' ? '视频' : '图片'}${a.duration ? ' · ' + sec(a.duration) + 's' : ''}</small></button>`,
            )
            .join('') || '<p class="fh-muted">导入第一张图片或一段视频。</p>';
      } catch (e) {
        inlineError(e.message);
      }
    }
    await load();
    d.querySelector('[data-upload]').addEventListener('change', async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const data = new FormData();
      data.append('file', file);
      try {
        e.target.disabled = true;
        await api('/api/assets', { method: 'POST', body: data });
        await load();
      } catch (err) {
        inlineError(err.message);
      } finally {
        e.target.disabled = false;
      }
    });
  }
  async function cameraStage() {
    const s = shot();
    if (!s) return;
    await flush();
    const { openCameraStage } = await import('./stage.js');
    stageCleanup = await openCameraStage({
      showModal,
      closeModal,
      shot: s,
      ratio: p.ratio,
      api,
      setBusy: (value) => {
        busy = value;
        updatedStatus();
      },
      onSave: async (stage, asset) => {
        const target = p.shots.find((item) => item.id === s.id);
        if (!target) throw Error('镜头已不存在。');
        record();
        target.stage = stage;
        if (asset) {
          target.assetId = asset.id;
          target.trimStart = 0;
          if (!assets.some((a) => a.id === asset.id)) assets = [...assets, asset];
        }
        localHistoryKey = '';
        mark();
        await flush();
        paint();
        toast(asset ? '取景图已绑定到镜头' : '机位已保存');
      },
    });
  }
  async function createMotionCard() {
    const selectedShot = shot();
    if (!selectedShot || busy) return;
    closeModal();
    busy = true;
    updatedStatus();
    try {
      await flush();
      const { makeTitleCard } = await import('./motion.js');
      const next = await makeTitleCard(p, selectedShot.id, api);
      if (!next || !alive) return;
      record();
      p = clone(next);
      defaults();
      assets = await api('/api/assets');
      panel = 'shot';
      paint();
      toast('动态字卡已绑定到镜头');
    } finally {
      busy = false;
      updatedStatus();
    }
  }
  async function generateImage() {
    const s = shot();
    if (!s || !capabilities.image) return;
    if (!String(s.prompt || '').trim() && !String(s.description || '').trim()) {
      toast('先填写画面提示词或镜头描述。');
      return;
    }
    showModal(
      '生成镜头画面',
      `<div class="fh-form"><p class="fh-muted">将调用已配置的图像模型，按服务商费率计费。生成结果会绑定到「${esc(s.title)}」。</p><pre class="fh-result">${esc(s.prompt || s.description)}</pre><p class="fh-msg" role="status" hidden></p><footer class="fh-dlgfoot"><button class="fh-btn" data-ed="close-modal">取消</button><button class="fh-btn primary" data-ed="confirm-image" data-id="${esc(s.id)}">确认生成</button></footer></div>`,
    );
  }
  async function confirmImage(button) {
    if (busy) return;
    busy = true;
    button.disabled = true;
    button.textContent = '生成中…';
    try {
      await flush();
      const next = await api(endpoint + '/shots/' + key(button.dataset.id) + '/image', {
        method: 'POST',
        body: { revision: p.revision },
      });
      record();
      p = clone(next);
      defaults();
      assets = await api('/api/assets');
      closeModal();
      paint();
      toast('画面已绑定到镜头');
    } catch (e) {
      inlineError(e.message);
    } finally {
      busy = false;
      button.disabled = false;
      button.textContent = '确认生成';
      updatedStatus();
    }
  }
  function skillDialog() {
    if (!skillList.length) {
      toast('当前没有可运行的技能。');
      return;
    }
    if (!skillList.some((s) => s.id === selectedSkill)) selectedSkill = skillList[0].id;
    const content = `<form class="fh-form" data-form="skill"><label class="fh-field"><span>项目技能</span><select name="skill">${skillList.map((s) => `<option value="${esc(s.id)}" ${s.id === selectedSkill ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}</select></label><p class="fh-muted fh-skilldesc"></p><label class="fh-field"><span>补充指令</span><textarea name="instruction" rows="3" placeholder="例如：重点检查前后三个镜头的连续性"></textarea></label><label class="fh-check" data-cloud-confirm hidden><input type="checkbox" name="approve">确认将项目分镜和这次指令提交给 LibTV，使用账户额度</label><p class="fh-msg" role="status" hidden></p><div class="fh-skillresult"></div><footer class="fh-dlgfoot"><button class="fh-btn" type="button" data-ed="close-modal">关闭</button><button class="fh-btn primary" type="submit">${ic('play', 14)}运行技能</button></footer></form>`;
    const d = showModal('创作技能', content),
      select = d.querySelector('[name="skill"]');
    const setInfo = () => {
      selectedSkill = select.value;
      const info = skillList.find((s) => s.id === selectedSkill) || {},
        remote = selectedSkill === 'libtv-submit' || selectedSkill === 'libtv-status';
      const form = d.querySelector('form');
      form.elements.approve.checked = false;
      form.elements.approve.required = !!info.requiresConfirmation;
      d.querySelector('[data-cloud-confirm]').hidden = !info.requiresConfirmation;
      form.elements.instruction.required = !!info.requiresInstruction;
      form.elements.instruction.placeholder =
        selectedSkill === 'libtv-status'
          ? '输入 LibTV 会话编号'
          : selectedSkill === 'libtv-submit'
            ? '描述需要在 LibTV 生成的内容'
            : '例如：重点检查前后三个镜头的连续性';
      d.querySelector('.fh-skilldesc').textContent =
        (info.description || '') + (remote && !capabilities.libtv ? ' 请先在设置中配置 LibTV 账户。' : '');
      form.querySelector('[type="submit"]').disabled = remote && !capabilities.libtv;
      d.querySelector('.fh-skillresult').replaceChildren();
    };
    select.addEventListener('change', setInfo);
    setInfo();
  }
  function remoteLinks(result) {
    const links = [];
    const add = (url, label, index) => {
      try {
        const u = new URL(url);
        if (['http:', 'https:'].includes(u.protocol)) {
          links.push(
            `<a class="fh-btn" href="${esc(u.href)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`,
          );
          if (
            Number.isInteger(index) &&
            result.skillId === 'libtv-status' &&
            result.id &&
            u.protocol === 'https:' &&
            u.host === 'libtv-res.liblib.art'
          )
            links.push(
              `<button type="button" class="fh-btn" data-ed="import-remote" data-run="${esc(result.id)}" data-index="${index}">存入素材库</button>`,
            );
        }
      } catch {}
    };
    if (result.projectUrl) add(result.projectUrl, '在 LibTV 查看');
    if (Array.isArray(result.media))
      result.media.slice(0, 20).forEach((u, i) => add(u, '查看生成物 ' + (i + 1), i));
    if (result.sessionId)
      links.push('<button type="button" class="fh-btn" data-ed="query-remote">查询这次作业</button>');
    return links.length ? '<div class="fh-result-links">' + links.join('') + '</div>' : '';
  }
  function skillOutput(result) {
    const cuts =
      Array.isArray(result.segments) && result.segments.length
        ? '<button type="button" class="fh-btn" data-ed="append-cuts">将候选追加到时间线</button>'
        : '';
    const card =
      result.skillId === 'motion' && shot()
        ? '<button type="button" class="fh-btn" data-ed="motion-card">制作动态字卡</button>'
        : '';
    return `<h3>${esc(result.title || '技能结果')}</h3><pre class="fh-result">${esc(result.text || '')}</pre>${remoteLinks(result)}${cuts}${card}`;
  }
  async function runSkill(form) {
    if (busy || !form.reportValidity()) return;
    busy = true;
    const btn = form.querySelector('[type=submit]');
    form.querySelector('select').disabled = true;
    btn.disabled = true;
    const msg = form.querySelector('.fh-msg');
    msg.hidden = false;
    msg.className = 'fh-msg';
    msg.textContent = '技能运行中…';
    try {
      await flush();
      const result = await api(endpoint + '/skills/' + key(selectedSkill), {
        method: 'POST',
        body: { instruction: form.elements.instruction.value },
      });
      skillResult = {
        ...result,
        title: result.title || '技能结果',
        text: result.text || JSON.stringify(result, null, 2),
      };
      try {
        const rows = await api(endpoint + '/history');
        if (Array.isArray(rows)) historyRows = rows;
      } catch {}
      msg.hidden = true;
      form.querySelector('.fh-skillresult').innerHTML = skillOutput(skillResult);
      panel = 'director';
      paint();
    } catch (e) {
      inlineError(e.message);
    } finally {
      busy = false;
      btn.disabled = false;
      form.querySelector('select').disabled = false;
      updatedStatus();
    }
  }
  function preview() {
    if (!p.shots.length) return;
    const d = showModal(
      '分镜预览',
      `<div class="fh-preview"><div class="fh-screen"></div>
      <div class="fh-p-transport">${iconButton('prev-frame', '上一个镜头', 'left')}<button type="button" class="fh-icon fh-p-play" aria-label="播放预览">${ic('play')}</button>${iconButton('next-frame', '下一个镜头', 'right')}<input type="range" class="fh-p-seek" min="0" step="0.05" value="0" aria-label="播放进度"><span class="fh-p-time"></span></div>
      <div class="fh-preview-caption"></div></div>`,
      'wide',
    );
    const screen = d.querySelector('.fh-screen'),
      range = d.querySelector('.fh-p-seek'),
      play = d.querySelector('.fh-p-play'),
      duration = totalTime(p.shots),
      captions = d.querySelector('.fh-preview-caption');
    const [rw, rh] = String(p.ratio || '16:9')
      .split(':')
      .map(Number);
    const aspect = Number.isFinite(rw / rh) && rh > 0 ? rw / rh : 16 / 9;
    screen.style.setProperty('--ratio', String(aspect));
    screen.style.width = 'min(100%, ' + 50 * aspect + 'dvh)';
    range.max = duration;
    const starts = [];
    let elapsed = 0;
    for (const s of p.shots) {
      starts.push(elapsed);
      elapsed += durationOf(s);
    }
    let now = 0,
      active = -1,
      playing = false,
      lastTick = 0,
      raf = null,
      bg = null;
    const music = assets.find((a) => a.id === p.audioAssetId && a.type === 'audio');
    if (music && safeURL(music.url)) {
      bg = new Audio(safeURL(music.url));
      bg.loop = true;
      bg.volume = 0.25;
    }
    function syncVideo(force) {
      const s = p.shots[active],
        v = screen.querySelector('video');
      if (v && force) {
        const offset = Math.max(0, Number(s.trimStart) || 0) + Math.max(0, now - starts[active]);
        const position = () => {
          try {
            v.currentTime = Math.min(
              offset,
              Number.isFinite(v.duration) ? Math.max(v.duration - 0.04, 0) : offset,
            );
          } catch {}
        };
        if (v.readyState) position();
        else v.addEventListener('loadedmetadata', position, { once: true });
      }
      if (v && playing && v.paused && !v.ended) v.play().catch(() => {});
      else if (v && !playing && !v.paused) v.pause();
      if (bg && force) {
        const ptime = () => {
          if (Number.isFinite(bg.duration) && bg.duration > 0) bg.currentTime = now % bg.duration;
        };
        if (bg.readyState) ptime();
        else bg.addEventListener('loadedmetadata', ptime, { once: true });
      }
    }
    function draw(force = false) {
      let ix = 0;
      for (let i = 1; i < starts.length && now >= starts[i]; i++) ix = i;
      const changed = ix !== active;
      active = ix;
      const s = p.shots[ix],
        a = assetOf(s),
        u = safeURL(a?.url);
      if (changed) {
        const previous = screen.querySelector('video');
        if (previous) previous.pause();
        screen.innerHTML = `<div class="fh-screen-media">${a?.type === 'video' && u ? `<video playsinline preload="auto" src="${esc(u)}"></video>` : a?.type === 'image' && u ? `<img src="${esc(u)}" alt="${esc(s.title)}">` : `<span class="fh-titlecard">${ic('frame', 34)}<b>${esc(s.title)}</b></span>`}</div><span class="fh-screen-id">SHOT　${indexLabel(ix)}</span>`;
        captions.innerHTML = `<strong>${indexLabel(ix)}　${esc(s.title)}</strong><span>${esc(s.voiceover || s.description || '')}</span>`;
      }
      syncVideo(changed || force);
      range.value = String(now);
      d.querySelector('.fh-p-time').textContent = timecode(now) + ' / ' + timecode(duration);
      play.innerHTML = ic(playing ? 'pause' : 'play');
      play.setAttribute('aria-label', playing ? '暂停预览' : '播放预览');
    }
    function tick(t) {
      if (!playing) return;
      if (lastTick) now += (t - lastTick) / 1000;
      lastTick = t;
      if (now >= duration) {
        now = duration;
        playing = false;
        bg?.pause();
      }
      draw();
      if (playing) raf = requestAnimationFrame(tick);
    }
    play.onclick = () => {
      playing = !playing;
      if (now >= duration) now = 0;
      lastTick = 0;
      draw(true);
      if (playing) {
        bg?.play().catch(() => {});
        raf = requestAnimationFrame(tick);
      } else {
        bg?.pause();
        cancelAnimationFrame(raf);
      }
    };
    range.oninput = () => {
      now = Number(range.value);
      lastTick = 0;
      draw(true);
    };
    d.querySelector('[data-ed="prev-frame"]').onclick = () => {
      now = starts[Math.max(0, active - 1)];
      lastTick = 0;
      draw(true);
    };
    d.querySelector('[data-ed="next-frame"]').onclick = () => {
      now = starts[Math.min(p.shots.length - 1, active + 1)];
      lastTick = 0;
      draw(true);
    };
    previewStop = () => {
      playing = false;
      cancelAnimationFrame(raf);
      screen.querySelector('video')?.pause();
      bg?.pause();
    };
    draw(true);
  }
  function exportDialog() {
    const missing = p.shots.filter((s) => !assetOf(s) || !['image', 'video'].includes(assetOf(s)?.type));
    const available = p.shots.length > 0 && !missing.length && capabilities.ffmpeg !== false;
    const d = showModal(
      '导出项目',
      `<div class="fh-export"><section class="fh-render"><span class="fh-emblem">${ic('clip', 22)}</span><div><h3>渲染 MP4</h3><p>${esc(p.ratio)} · ${p.shots.length} 镜 · ${sec(totalTime(p.shots))} 秒</p></div><button class="fh-btn primary" data-ed="render" ${available ? '' : 'disabled'}>开始渲染</button></section>${!available ? `<p class="fh-muted">${p.shots.length ? (capabilities.ffmpeg === false ? '当前环境未启用视频渲染。' : '请先绑定画面素材：' + missing.map((s) => indexLabel(p.shots.indexOf(s))).join('、') + ' 镜。') : '请先添加镜头。'}</p>` : ''}<div class="fh-job"></div><h3>制作文件</h3>
    ${[
      ['bundle', '可迁移项目包', '项目数据和已绑定的媒体素材'],
      ['json', '项目数据', '完整镜头、画布坐标与连接'],
      ['srt', '字幕文件', '按镜头顺序排列的时间码和台词'],
      ['edl', '剪辑清单', '在剪辑软件中继续编排镜头'],
    ]
      .map(
        ([id, title, subtitle]) =>
          `<button class="fh-exportrow" data-ed="download" data-format="${id}"><b>.${id.toUpperCase()}</b><span><strong>${title}</strong><small>${subtitle}</small></span>${ic('export', 16)}</button>`,
      )
      .join('')}<p class="fh-msg" role="status" hidden></p></div>`,
    );
    showJob();
    if (!lastJob)
      api('/api/jobs')
        .then((rows) => {
          if (!alive || lastJob || exportRunning || !Array.isArray(rows)) return;
          lastJob =
            rows
              .filter((row) => row.projectId === p.id)
              .sort((a, b) => String(b.created).localeCompare(String(a.created)))[0] || null;
          showJob();
          if (['running', 'queued'].includes(lastJob?.status)) monitorJob();
        })
        .catch(() => {});
    return d;
  }
  function showJob() {
    const el = modal?.querySelector('.fh-job');
    if (!el) return;
    const b = modal.querySelector('[data-ed="render"]');
    if (b && lastJob)
      b.disabled =
        exportRunning ||
        ['running', 'queued'].includes(lastJob.status) ||
        !p.shots.length ||
        p.shots.some((s) => !assetOf(s) || !['image', 'video'].includes(assetOf(s)?.type)) ||
        capabilities.ffmpeg === false;
    if (!lastJob) {
      el.innerHTML = '';
      return;
    }
    const j = lastJob;
    if (j.status === 'done' && safeURL(j.url))
      el.innerHTML = `<a class="fh-btn" download href="${esc(safeURL(j.url))}">${ic('export', 15)}下载视频${j.revision != null ? ' · v' + esc(j.revision) : ''}</a>${j.revision != null && j.revision !== p.revision ? '<p class="fh-muted">此导出来自较早版本，重新渲染可使用当前时间线。</p>' : ''}`;
    else if (j.status === 'error')
      el.innerHTML = `<p class="fh-msg issue" role="status">${esc(j.error || '渲染失败')}</p>`;
    else {
      const progress = clamp(Number(j.progress) || 0, 0, 100);
      el.innerHTML = `<p class="fh-msg" role="status">${j.status === 'queued' ? '等待渲染' : '正在渲染'} · ${Math.round(progress)}%</p><progress value="${progress}" max="100"></progress>`;
    }
  }
  async function monitorJob() {
    if (!alive || !lastJob?.id) return;
    try {
      const job = await api('/api/jobs/' + key(lastJob.id));
      lastJob = job;
      showJob();
      if (job.status === 'done') {
        toast('渲染完成，可在导出窗口下载');
        return;
      }
      if (job.status === 'error') {
        toast(job.error || '渲染失败');
        return;
      }
      jobTimer = setTimeout(monitorJob, 1000);
    } catch (e) {
      lastJob = { ...lastJob, status: 'error', error: e.message };
      showJob();
    }
  }
  async function renderMovie() {
    if (exportRunning || ['running', 'queued'].includes(lastJob?.status)) return;
    exportRunning = true;
    const btn = modal?.querySelector('[data-ed="render"]');
    if (btn) btn.disabled = true;
    try {
      await flush();
      lastJob = await api(endpoint + '/render', { method: 'POST', body: { revision: p.revision } });
      showJob();
      await monitorJob();
    } catch (e) {
      inlineError(e.message);
      if (btn) btn.disabled = false;
    } finally {
      exportRunning = false;
      showJob();
    }
  }
  async function download(format) {
    await flush();
    const a = document.createElement('a');
    a.href = (location.pathname.startsWith('/framehouse/') ? '/framehouse' : '') + endpoint + '/export?format=' + key(format);
    a.download = '';
    document.body.append(a);
    a.click();
    a.remove();
  }
  function saveRecovery() {
    showModal(
      '保存状态',
      `<div class="fh-form"><p class="fh-msg issue">${esc(saveError)}</p><p class="fh-muted">可以把目前编辑的版本下载到本机，或载入服务器上的最新版本。</p><footer class="fh-dlgfoot"><button class="fh-btn" data-ed="local-backup">下载本地副本</button><button class="fh-btn" data-ed="reload-project">载入服务器版本</button><button class="fh-btn primary" data-ed="retry-save">重试保存</button></footer></div>`,
    );
  }
  function addShot() {
    mutate(() => {
      const i = p.shots.length,
        id = uid(),
        prev = p.shots.at(-1);
      p.shots.push({
        id,
        title: '新镜头 ' + indexLabel(i),
        description: '',
        camera: '',
        duration: 4,
        voiceover: '',
        prompt: '',
        assetId: '',
        ...defaultPoint(i),
      });
      if (prev) p.edges.push({ from: prev.id, to: id });
      selected = id;
      panel = 'shot';
    });
    if (mode === 'board') fit();
  }
  function duplicate() {
    const s = shot();
    if (!s) return;
    mutate(() => {
      const i = p.shots.indexOf(s),
        pos = point(s, i),
        copy = { ...clone(s), id: uid(), title: (s.title || '镜头') + ' 副本', x: pos.x + 32, y: pos.y + 42 };
      p.shots.splice(i + 1, 0, copy);
      selected = copy.id;
    });
  }
  function deletePrompt() {
    const s = shot();
    if (!s) return;
    showModal(
      '删除镜头',
      `<div class="fh-form"><p class="fh-muted">删除「${esc(s.title)}」以及它的 ${p.edges.filter((e) => e.from === s.id || e.to === s.id).length} 条连接？</p><footer class="fh-dlgfoot"><button class="fh-btn" data-ed="close-modal">取消</button><button class="fh-btn danger" data-ed="confirm-delete" data-id="${esc(s.id)}">删除镜头</button></footer></div>`,
    );
  }
  function reorder(from, to) {
    const i = p.shots.findIndex((s) => s.id === from),
      j = p.shots.findIndex((s) => s.id === to);
    if (i < 0 || j < 0 || i === j) return;
    mutate(() => {
      p.shots.forEach((s, n) => Object.assign(s, point(s, n)));
      const [s] = p.shots.splice(i, 1);
      p.shots.splice(j, 0, s);
      selected = s.id;
    });
  }
  function startLink(id) {
    if (p.shots.length < 2) {
      toast('至少需要两个镜头才能连线。');
      return;
    }
    connecting = id;
    mobilePanel = false;
    mode = 'board';
    paint();
  }
  function finishLink(target) {
    if (!connecting) return;
    if (target === connecting) {
      toast('请选择另一个镜头。');
      return;
    }
    if (p.edges.some((e) => e.from === connecting && e.to === target)) {
      toast('这两个镜头已连接。');
      connecting = '';
      paintLinkMessage();
      return;
    }
    mutate(() => {
      p.edges.push({ from: connecting, to: target });
      connecting = '';
      selected = target;
    });
  }
  async function handleAction(button, event) {
    const act = button.dataset.ed,
      id = button.dataset.id || button.closest('[data-shot]')?.dataset.shot || selected;
    if (busy && !['prev-frame', 'next-frame'].includes(act)) return;
    switch (act) {
      case 'return-director':
        await flush();
        await actions.goDirector?.();
        break;
      case 'home':
        try {
          await flush();
          dispose();
          await actions.home?.();
        } catch (e) {
          if (saveError) saveRecovery();
          else toast(e.message);
        }
        break;
      case 'save':
        if (saveError) saveRecovery();
        else {
          await flush();
          toast('项目已保存');
        }
        break;
      case 'retry-save':
        try {
          await flush();
          closeModal();
        } catch {
          saveRecovery();
        }
        break;
      case 'reload-project': {
        const fresh = await api(endpoint);
        clearTimeout(saveTimer);
        p = clone(fresh);
        stored = dirty;
        saveError = '';
        undoStack = [];
        redoStack = [];
        defaults();
        closeModal();
        paint();
        fit();
        break;
      }
      case 'local-backup': {
        const url = URL.createObjectURL(new Blob([JSON.stringify(p, null, 2)], { type: 'application/json' }));
        const a = document.createElement('a');
        a.href = url;
        a.download = (p.title || '项目') + '.json';
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 8000);
        break;
      }
      case 'board':
      case 'list':
        mode = act;
        paintWorkspace();
        break;
      case 'shot-panel':
      case 'director-panel':
        panel = act === 'shot-panel' ? 'shot' : 'director';
        paintPanel();
        break;
      case 'mobile-panel':
        mobilePanel = true;
        paintPanel();
        break;
      case 'mobile-close':
        mobilePanel = false;
        paintPanel();
        break;
      case 'undo':
        applyHistory(false);
        break;
      case 'redo':
        applyHistory(true);
        break;
      case 'versions':
        await review.versions();
        break;
      case 'proposals':
        review.proposalForm();
        break;
      case 'brief':
        briefDialog();
        break;
      case 'preview':
        preview();
        break;
      case 'export':
        exportDialog();
        break;
      case 'settings':
        await flush();
        await actions.settings?.();
        break;
      case 'close-modal':
        closeModal();
        break;
      case 'fit':
        fit();
        break;
      case 'minus':
        zoom(1 / 1.2);
        break;
      case 'plus':
        zoom(1.2);
        break;
      case 'pointer':
      case 'hand':
        hand = act === 'hand';
        connecting = '';
        paintWorkspace();
        break;
      case 'fold':
        timelineExpanded = !timelineExpanded;
        paintTimeline();
        break;
      case 'add':
        addShot();
        break;
      case 'duplicate':
        duplicate();
        break;
      case 'delete':
        deletePrompt();
        break;
      case 'confirm-delete':
        closeModal();
        mutate(() => {
          const i = p.shots.findIndex((s) => s.id === id);
          if (i < 0) return;
          p.shots.splice(i, 1);
          p.edges = p.edges.filter((e) => e.from !== id && e.to !== id);
          selected = p.shots[Math.min(i, p.shots.length - 1)]?.id || '';
          if (connecting === id) connecting = '';
        });
        break;
      case 'earlier':
      case 'later': {
        const i = p.shots.findIndex((s) => s.id === id),
          target = p.shots[i + (act === 'earlier' ? -1 : 1)];
        if (target) reorder(id, target.id);
        break;
      }
      case 'bind':
        await assetDialog();
        break;
      case 'pick-asset':
        closeModal();
        mutate(() => {
          const s = shot();
          if (s) {
            s.assetId = id;
            s.trimStart = 0;
          }
        });
        break;
      case 'unbind':
        mutate(() => {
          const s = shot();
          if (s) {
            s.assetId = '';
            s.trimStart = 0;
          }
        });
        break;
      case 'link-out':
      case 'start-link':
        if (connecting) finishLink(id);
        else startLink(id);
        break;
      case 'link-in':
        if (connecting) finishLink(id);
        else toast('先点起始镜头右侧的圆点，再点这里。');
        break;
      case 'unlink-mode':
        connecting = '';
        paintLinkMessage();
        break;
      case 'remove-edge':
        mutate(() => {
          p.edges = p.edges.filter((e) => !(e.from === button.dataset.from && e.to === button.dataset.to));
        });
        break;
      case 'skills':
        skillDialog();
        break;
      case 'open-run': {
        const result = historyRows.find((row) => row.id === id);
        if (result) {
          skillResult = result;
          showModal(
            '运行产出',
            '<div class="fh-skillresult">' +
              skillOutput(result) +
              '</div><p class="fh-msg" role="status" hidden></p>',
          );
        }
        break;
      }
      case 'import-remote': {
        button.disabled = true;
        const title = button.textContent;
        button.textContent = '导入中…';
        try {
          const asset = await api(endpoint + '/results/' + key(button.dataset.run) + '/import', {
            method: 'POST',
            body: { index: Number(button.dataset.index) },
          });
          assets = await api('/api/assets');
          button.textContent = '已存入素材库';
          toast('已导入 ' + (asset.name || '生成物'));
        } catch (err) {
          button.disabled = false;
          button.textContent = title;
          throw err;
        }
        break;
      }
      case 'query-remote':
        selectedSkill = 'libtv-status';
        skillDialog();
        if (modal?.querySelector('[name="instruction"]'))
          modal.querySelector('[name="instruction"]').value = skillResult?.sessionId || '';
        break;
      case 'append-cuts': {
        const candidates = (skillResult?.segments || []).filter(
          (c) =>
            assets.some((a) => a.id === c.assetId && a.type === 'video') &&
            Number.isFinite(Number(c.in)) &&
            Number(c.in) >= 0 &&
            Number(c.out) - Number(c.in) >= 0.1,
        );
        if (!candidates.length) {
          inlineError('没有可加入的有效素材片段。');
          break;
        }
        if (
          candidates.some((c) => c.out - c.in > 600) ||
          p.shots.length + candidates.length > 120 ||
          totalTime(p.shots) + candidates.reduce((n, c) => n + c.out - c.in, 0) > 3600
        ) {
          inlineError('候选超出项目的单镜时长、总片长或镜头数限制。');
          break;
        }
        closeModal();
        mutate(() => {
          for (const c of candidates) {
            const i = p.shots.length,
              prev = p.shots.at(-1),
              s = {
                id: uid(),
                title:
                  (c.name || assets.find((a) => a.id === c.assetId)?.name || '片段') + ' · ' + timecode(c.in),
                description: '',
                prompt: '',
                camera: '',
                voiceover: '',
                assetId: c.assetId,
                duration: Math.round((c.out - c.in) * 1000) / 1000,
                trimStart: Number(c.in),
                ...defaultPoint(i),
              };
            if (prev) p.edges.push({ from: prev.id, to: s.id });
            p.shots.push(s);
            selected = s.id;
          }
          panel = 'shot';
        });
        fit();
        toast('已加入 ' + candidates.length + ' 个镜头');
        break;
      }
      case 'stage':
        await cameraStage();
        break;
      case 'motion-card':
        await createMotionCard();
        break;
      case 'generate-image':
        await generateImage();
        break;
      case 'confirm-image':
        await confirmImage(button);
        break;
      case 'download':
        await download(button.dataset.format);
        break;
      case 'render':
        await renderMovie();
        break;
    }
  }
  function wire() {
    root.addEventListener(
      'click',
      (e) => {
        if (suppressClick) {
          suppressClick = false;
          return;
        }
        const btn = e.target.closest('[data-ed]');
        if (btn) {
          handleAction(btn, e).catch((err) => {
            if (modal) inlineError(err.message);
            else toast(err.message);
          });
          return;
        }
        const node = e.target.closest('[data-shot]');
        if (node) {
          const id = node.dataset.shot;
          if (connecting) finishLink(id);
          else choose(id, true);
        }
      },
      { signal },
    );
    root.addEventListener(
      'submit',
      (e) => {
        const form = e.target;
        if (!form.dataset.form) return;
        e.preventDefault();
        if (form.dataset.form === 'brief') submitBrief(form, e.submitter?.value === 'plan');
        else if (form.dataset.form === 'skill') runSkill(form);
      },
      { signal },
    );
    root.addEventListener(
      'input',
      (e) => {
        const el = e.target,
          k = el.dataset.field,
          s = shot();
        if (!k || !s || busy) return;
        let val = el.value;
        if (el.type === 'number') {
          if (!el.validity.valid || !val) return;
          val = Number(val);
        }
        if (localHistoryKey !== s.id + ':' + k) {
          record();
          localHistoryKey = s.id + ':' + k;
        }
        s[k] = val;
        mark();
        paintHeader();
        paintWorkspace();
      },
      { signal },
    );
    root.addEventListener(
      'focusout',
      (e) => {
        const el = e.target;
        if (!el.dataset?.field) return;
        if (el.type === 'number' && (!el.value || !el.validity.valid))
          el.value = String(shot()?.[el.dataset.field] ?? 0);
        localHistoryKey = '';
      },
      { signal },
    );
    const stage = $('.fh-stage'),
      contacts = new Map();
    let gesture = null,
      pinch = null;
    stage.addEventListener(
      'pointerdown',
      (e) => {
        if (busy || e.target.closest('button') || e.button > 1) return;
        contacts.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (contacts.size === 2) {
          if (gesture?.moved && gesture.isNode) mark();
          dragging = false;
          stage.classList.remove('is-dragging');
          gesture = null;
          const [a, b] = [...contacts.values()],
            r = stage.getBoundingClientRect();
          pinch = {
            distance: Math.hypot(a.x - b.x, a.y - b.y),
            x: (a.x + b.x) / 2 - r.left,
            y: (a.y + b.y) / 2 - r.top,
          };
          stage.setPointerCapture(e.pointerId);
          return;
        }
        const node = e.target.closest('.fh-node'),
          shotId = node?.dataset.shot,
          isNode = !!node && !hand && e.button === 0 && !connecting;
        const s = shotId ? p.shots.find((x) => x.id === shotId) : null,
          pt = s ? point(s, p.shots.indexOf(s)) : { x: 0, y: 0 };
        gesture = {
          id: e.pointerId,
          s,
          node,
          isNode,
          startX: e.clientX,
          startY: e.clientY,
          x: isNode ? pt.x : px,
          y: isNode ? pt.y : py,
          moved: false,
        };
      },
      { signal },
    );
    stage.addEventListener(
      'pointermove',
      (e) => {
        if (!contacts.has(e.pointerId)) return;
        contacts.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (pinch && contacts.size >= 2) {
          const [a, b] = [...contacts.values()],
            r = stage.getBoundingClientRect(),
            dst = Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)),
            x = (a.x + b.x) / 2 - r.left,
            y = (a.y + b.y) / 2 - r.top;
          zoom(dst / Math.max(1, pinch.distance), pinch.x, pinch.y);
          px += x - pinch.x;
          py += y - pinch.y;
          pinch = { distance: dst, x, y };
          setTransform();
          return;
        }
        if (!gesture || e.pointerId !== gesture.id) return;
        const g = gesture,
          dx = e.clientX - g.startX,
          dy = e.clientY - g.startY;
        if (!g.moved && Math.hypot(dx, dy) < 4) return;
        if (!g.moved) {
          g.moved = true;
          dragging = true;
          stage.setPointerCapture(e.pointerId);
          if (g.isNode) {
            record();
            choose(g.s.id);
          }
          stage.classList.add('is-dragging');
        }
        if (g.isNode) {
          const x = clamp(Math.round(g.x + dx / scale), -100000, 100000),
            y = clamp(Math.round(g.y + dy / scale), -100000, 100000);
          g.s.x = x;
          g.s.y = y;
          g.node.style.left = x + 'px';
          g.node.style.top = y + 'px';
          paintLines();
        } else {
          px = g.x + dx;
          py = g.y + dy;
          setTransform();
        }
      },
      { signal },
    );
    const endDrag = (e) => {
      contacts.delete(e.pointerId);
      if (pinch) {
        if (contacts.size < 2) pinch = null;
        suppressClick = true;
        setTimeout(() => (suppressClick = false), 100);
      }
      if (gesture?.id === e.pointerId) {
        if (gesture.moved) {
          if (gesture.isNode) mark();
          suppressClick = true;
          setTimeout(() => (suppressClick = false), 100);
        }
        gesture = null;
        dragging = false;
        stage.classList.remove('is-dragging');
      }
      if (stage.hasPointerCapture(e.pointerId)) stage.releasePointerCapture(e.pointerId);
    };
    stage.addEventListener('pointerup', endDrag, { signal });
    stage.addEventListener('pointercancel', endDrag, { signal });
    window.addEventListener(
      'pointerup',
      (e) => {
        if (contacts.has(e.pointerId)) endDrag(e);
      },
      { signal },
    );
    stage.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        if (e.ctrlKey || e.metaKey || (!e.deltaX && !e.shiftKey && !Number.isInteger(e.deltaY))) {
          const r = stage.getBoundingClientRect();
          zoom(Math.exp(-clamp(e.deltaY, -120, 120) * 0.008), e.clientX - r.left, e.clientY - r.top);
        } else if (e.shiftKey || Math.abs(e.deltaX) > 0) {
          px -= e.deltaX || e.deltaY;
          py -= e.deltaX ? e.deltaY : 0;
          setTransform();
        } else {
          const r = stage.getBoundingClientRect();
          zoom(Math.exp(-clamp(e.deltaY, -120, 120) * 0.003), e.clientX - r.left, e.clientY - r.top);
        }
      },
      { passive: false, signal },
    );
    root.addEventListener(
      'dragstart',
      (e) => {
        const n = e.target.closest('[draggable=true][data-shot]');
        if (!n || busy) return;
        dragShot = n.dataset.shot;
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', dragShot);
      },
      { signal },
    );
    root.addEventListener(
      'dragover',
      (e) => {
        if (!dragShot) return;
        const row = e.target.closest('[draggable=true][data-shot]');
        if (row) {
          e.preventDefault();
          row.classList.add('drop-target');
        }
      },
      { signal },
    );
    root.addEventListener(
      'dragleave',
      (e) => {
        const row = e.target.closest('[draggable=true][data-shot]');
        if (row && !row.contains(e.relatedTarget)) row.classList.remove('drop-target');
      },
      { signal },
    );
    root.addEventListener(
      'drop',
      (e) => {
        const row = e.target.closest('[draggable=true][data-shot]');
        if (!dragShot || !row) return;
        e.preventDefault();
        reorder(dragShot, row.dataset.shot);
        dragShot = '';
      },
      { signal },
    );
    root.addEventListener(
      'dragend',
      () => {
        dragShot = '';
        root.querySelectorAll('.drop-target').forEach((n) => n.classList.remove('drop-target'));
      },
      { signal },
    );
    window.addEventListener(
      'keydown',
      (e) => {
        if (!alive || !root.isConnected || modal || busy || dragging || e.isComposing) return;
        const editing = e.target.closest('input,textarea,select,[contenteditable=true]'),
          mod = e.ctrlKey || e.metaKey;
        if (mod && e.key.toLowerCase() === 's') {
          e.preventDefault();
          flush().catch(() => saveRecovery());
          return;
        }
        if (editing) return;
        if (mod && e.key.toLowerCase() === 'z') {
          e.preventDefault();
          applyHistory(e.shiftKey);
          return;
        }
        if (e.key === 'Escape') {
          if (connecting) {
            connecting = '';
            paintLinkMessage();
          } else if (mobilePanel) {
            mobilePanel = false;
            paintPanel();
          }
          return;
        }
        if (e.key === 'Enter' && e.target.closest('[data-shot]')) {
          choose(e.target.closest('[data-shot]').dataset.shot, true);
          return;
        }
        if (!mod && e.key.toLowerCase() === 'f') {
          fit();
          return;
        }
        if (e.key === 'Delete' || e.key === 'Backspace') {
          if (shot()) {
            e.preventDefault();
            deletePrompt();
          }
          return;
        }
        if (['ArrowLeft', 'ArrowRight'].includes(e.key) && p.shots.length) {
          e.preventDefault();
          const i = clamp(p.shots.indexOf(shot()) + (e.key === 'ArrowLeft' ? -1 : 1), 0, p.shots.length - 1);
          choose(p.shots[i].id);
        }
      },
      { signal },
    );
    window.addEventListener(
      'beforeunload',
      (e) => {
        if (alive && dirty !== stored) {
          e.preventDefault();
          e.returnValue = '';
        }
      },
      { signal },
    );
  }
  function dispose() {
    alive = false;
    clearTimeout(saveTimer);
    clearTimeout(jobTimer);
    closeModal();
    resizeObserver?.disconnect();
    disposeController.abort();
  }
  const review = createReviewTools({
    getProject: () => p,
    getShot: shot,
    modelAvailable: () => capabilities.model,
    api,
    flush,
    showModal,
    closeModal,
    esc,
    toast,
    setBusy: (value) => {
      busy = value;
      updatedStatus();
    },
    applyProject: (next) => {
      record();
      p = clone(next);
      defaults();
      connecting = '';
      localHistoryKey = '';
      skillResult = null;
      paint();
      requestAnimationFrame(firstView);
      api(endpoint + '/history')
        .then((rows) => {
          if (alive && Array.isArray(rows)) {
            historyRows = rows;
            if (panel === 'director') paintPanel();
          }
        })
        .catch(() => {});
    },
  });
  buildShell();
  wire();
  paint();
  if (window.ResizeObserver) {
    let oldWidth = 0,
      oldHeight = 0;
    resizeObserver = new ResizeObserver(([entry]) => {
      const w = entry.contentRect.width,
        h = entry.contentRect.height;
      if (!alive || !w || !h) return;
      if (!oldWidth || Math.abs(w / oldWidth - 1) > 0.3) firstView();
      else if (oldWidth !== w || oldHeight !== h) {
        px += (w - oldWidth) / 2;
        py += (h - oldHeight) / 2;
        setTransform();
      }
      oldWidth = w;
      oldHeight = h;
    });
    resizeObserver.observe($('.fh-stage'));
  }
  requestAnimationFrame(() => {
    if (alive) firstView();
  });
  const loaded = await Promise.allSettled([
    api('/api/assets'),
    api('/api/skills'),
    api('/api/status'),
    api(endpoint + '/history'),
  ]);
  if (!alive || !root.isConnected) return { flush, dispose };
  assets = loaded[0].status === 'fulfilled' && Array.isArray(loaded[0].value) ? loaded[0].value : [];
  skillList = loaded[1].status === 'fulfilled' && Array.isArray(loaded[1].value) ? loaded[1].value : [];
  capabilities = loaded[2].status === 'fulfilled' ? loaded[2].value : {};
  historyRows = loaded[3].status === 'fulfilled' && Array.isArray(loaded[3].value) ? loaded[3].value : [];
  const loadErrors = loaded.flatMap((r, i) =>
    r.status === 'rejected' ? [['素材', '技能', '模型状态', '运行历史'][i]] : [],
  );
  if (loadErrors.length) toast(loadErrors.join('、') + '暂时无法载入');
  paint();
  requestAnimationFrame(() => {
    if (alive) firstView();
  });
  if (actions.initialSkill) {
    selectedSkill = actions.initialSkill;
    panel = 'director';
    paintPanel();
    skillDialog();
  } else if (actions.openDirector) briefDialog();
  return { flush, dispose };
}
