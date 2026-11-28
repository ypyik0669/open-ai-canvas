import { icon } from './icons.js';

const escape = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  );
const encode = encodeURIComponent;
const trim = (value) => String(value ?? '').trim();
const slot = (name, size = 16) => icon(name, size);
const ids = ['title', 'setting', 'script', 'storyboard', 'prompts', 'sound', 'facts', 'review'];
const headings = [
  '片名与创作方向',
  '人物与世界设定',
  '完整剧本',
  '逐镜分镜',
  '双语生成提示',
  '配音与字幕',
  '待核事实',
  '交付审查',
];
const short = ['片名', '设定', '剧本', '分镜', '双语提示', '配音字幕', '待核事实', '审查'];
const roles = ['导演', '编剧', '摄影', '场记', '剪辑'];
const glyphs = [
  'clapperboard',
  'layers',
  'notebook-pen',
  'list-video',
  'sparkles',
  'audio-lines',
  'scan-line',
  'check-check',
];
const names = {
  title: '片名',
  name: '名称',
  subtitle: '副标题',
  tagline: '标语',
  rationale: '创作理由',
  logline: '故事梗概',
  synopsis: '剧情梗概',
  creativeIntent: '创作意图',
  setting: '设定',
  world: '世界设定',
  characters: '人物',
  role: '角色',
  description: '说明',
  content: '内容',
  text: '内容',
  body: '内容',
  mood: '情绪',
  tone: '调性',
  style: '视觉风格',
  visualStyle: '视觉风格',
  look: '造型',
  location: '场地',
  locations: '场地',
  era: '时代',
  audience: '受众',
  act: '幕',
  scene: '场次',
  time: '时间',
  timecode: '时间码',
  start: '开始',
  end: '结束',
  duration: '时长',
  action: '动作',
  visual: '画面',
  camera: '摄影',
  lens: '焦距',
  movement: '运镜',
  dialogue: '对白',
  line: '台词',
  voiceover: '旁白',
  subtitleZh: '中文字幕',
  subtitleEn: '英文字幕',
  speaker: '说话人',
  sound: '声音',
  music: '配乐',
  item: '事项',
  fact: '事实',
  claim: '表述',
  source: '依据',
  evidence: '依据',
  status: '状态',
  reason: '原因',
  priority: '优先级',
  risk: '风险',
  check: '审查项',
  decision: '结论',
  suggestion: '建议',
  fix: '处理建议',
  question: '待确认问题',
  answer: '答复',
  notes: '备注',
  assets: '素材',
  requiredAssets: '待提供素材',
  zh: '中文',
  en: 'English',
  chinese: '中文',
  english: 'English',
  shot: '镜头',
  shotId: '镜头标识',
  durationSec: '秒数',
  in: '入点',
  out: '出点',
};
const time = (value) => {
  const n = new Date(value);
  return Number.isFinite(n.getTime())
    ? new Intl.DateTimeFormat('zh-CN', {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }).format(n)
    : '';
};
function getDraft(id) {
  try {
    return JSON.parse(localStorage.getItem('framehouse-director-v1:' + id) || '{}');
  } catch {
    return {};
  }
}
function setDraft(id, draft) {
  try {
    localStorage.setItem('framehouse-director-v1:' + id, JSON.stringify(draft));
  } catch {}
}
function plain(value) {
  if (value == null) return '';
  if (typeof value === 'string' || typeof value === 'number') return String(value).trim();
  if (typeof value === 'boolean') return value ? '是' : '否';
  if (Array.isArray(value)) return value.map(plain).filter(Boolean).join('\n\n');
  return Object.entries(value)
    .filter(([k, v]) => !['id', 'key', 'slug'].includes(k) && v != null && v !== '')
    .map(([k, v]) => (names[k] || k) + ' · ' + plain(v))
    .join('\n');
}
function markdownInline(text) {
  return escape(text).replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
}
function prose(raw) {
  const lines = String(raw || '').split(/\r?\n/),
    chunks = [];
  let list = [],
    paras = [];
  function pushP() {
    if (paras.length) {
      chunks.push('<p>' + paras.map(markdownInline).join('<br>') + '</p>');
      paras = [];
    }
  }
  function pushList() {
    if (list.length) {
      chunks.push('<ul>' + list.map((row) => '<li>' + markdownInline(row) + '</li>').join('') + '</ul>');
      list = [];
    }
  }
  for (const line of lines) {
    const x = line.trim();
    if (!x) {
      pushP();
      pushList();
      continue;
    }
    const h = x.match(/^#{1,6}\s+(.+)$/),
      li = x.match(/^[-*•]\s+(.+)$/);
    if (h) {
      pushP();
      pushList();
      chunks.push('<h4>' + markdownInline(h[1]) + '</h4>');
    } else if (li) {
      pushP();
      list.push(li[1]);
    } else {
      pushList();
      paras.push(x);
    }
  }
  pushP();
  pushList();
  return chunks.join('');
}
function structured(data, depth = 0) {
  if (data == null || data === '') return '';
  if (typeof data !== 'object') return '<div class="fd-prose">' + prose(plain(data)) + '</div>';
  if (Array.isArray(data)) {
    if (data.every((x) => typeof x === 'string'))
      return (
        '<ul class="fd-data-items">' +
        data
          .filter(Boolean)
          .map((v) => '<li>' + markdownInline(v) + '</li>')
          .join('') +
        '</ul>'
      );
    return (
      '<div class="fd-records">' +
      data.map((x) => '<article>' + structured(x, depth + 1) + '</article>').join('') +
      '</div>'
    );
  }
  const entries = Object.entries(data).filter(
    ([k, v]) =>
      !['id', 'key', 'type', 'slug'].includes(k) && v != null && v !== '' && !(Array.isArray(v) && !v.length),
  );
  if (!entries.length) return '';
  if (entries.length === 1 && ['text', 'body', 'content', 'markdown'].includes(entries[0][0]))
    return structured(entries[0][1], depth + 1);
  return (
    '<dl class="fd-fields">' +
    entries
      .map(
        ([k, v]) =>
          '<div><dt>' + escape(names[k] || k) + '</dt><dd>' + structured(v, depth + 1) + '</dd></div>',
      )
      .join('') +
    '</dl>'
  );
}
const read = (object, ...keys) => {
  for (const key of keys) {
    const v = key.split('.').reduce((v, k) => v?.[k], object);
    if (v !== undefined && v !== null && v !== '') return v;
  }
  return null;
};
function shotNumber(n) {
  return String(n + 1).padStart(2, '0');
}
function copyLabel(key, label = '复制') {
  return `<button class="fd-copy" type="button" data-fd="copy" data-copy="${escape(key)}" title="${escape(label)}" aria-label="${escape(label)}">${slot('copy', 14)}<span>${escape(label)}</span></button>`;
}
function button(act, label, icn, look = '') {
  return `<button type="button" class="fd-button ${look}" data-fd="${act}">${icn ? slot(icn, 15) : ''}${escape(label)}</button>`;
}
const completeStatus = (s) =>
  ['done', 'completed', 'ready', 'succeeded', 'success'].includes(String(s || '').toLowerCase());
const errorStatus = (s) => ['failed', 'error', 'cancelled', 'canceled'].includes(String(s || '').toLowerCase());
const activeStatus = (s) =>
  ['queued', 'pending', 'running', 'producing', 'processing'].includes(String(s || '').toLowerCase());

export async function openDirector(host, api, actions = {}, sessionId = '') {
  if (!document.querySelector('link[data-director]')) {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = new URL('./director.css', import.meta.url).href;
    css.dataset.director = '';
    document.head.append(css);
  }
  const root = document.createElement('section');
  root.className = 'fd-root';
  host.replaceChildren(root);
  const $ = (s) => root.querySelector(s),
    ctl = new AbortController(),
    signal = ctl.signal;
  const notify = (m) => actions.toast?.(m);
  let alive = true,
    session = null,
    sessions = [],
    recipes = [],
    job = null,
    jobTimer = null,
    chatTimer = null,
    inFlight = '',
    tab = 0,
    shotIndex = 0,
    mobileView = 'packet',
    copybook = {},
    loadError = '',
    sourceOpen = false,
    recipeOpen = false;
  const storageKey = sessionId || 'new',
    draft = getDraft(storageKey);
  if (actions.defaultEngine && !sessionId) draft.engine = actions.defaultEngine;
  if (!draft.engine) draft.engine = 'ondevice';
  const endpoint = '/api/director/' + encode(sessionId);
  const goSession = (id) => actions.go?.('director/' + encode(id));
  const activeJob = () => Boolean(job?.id && activeStatus(job.status));
  const waiting = () => Boolean(inFlight || activeJob() || session?.conversationBusy);
  const goHome = () => actions.go?.('director');
  const remember = () => setDraft(storageKey, draft);
  const register = (key, value) => {
    copybook[key] = plain(value);
    return key;
  };
  const stamp = (label) => `<span class="fd-stamp">${escape(label)}</span>`;
  async function get(path, fallback) {
    try {
      return await api(path);
    } catch {
      return fallback;
    }
  }
  function dispose() {
    alive = false;
    ctl.abort();
    clearTimeout(jobTimer);
    clearTimeout(chatTimer);
    if (recipeOpen) closeRecipe();
  }
  function showError(message) {
    const n = $('.fd-error');
    if (n) {
      n.textContent = message;
      n.hidden = !message;
    } else notify(message);
  }
  function heading(title, subtitle = '') {
    return `<header class="fd-heading"><div><h1>${escape(title)}</h1>${subtitle ? `<p>${escape(subtitle)}</p>` : ''}</div></header>`;
  }
  function engines(selected, disabled = false) {
    return `<span class="fd-engine"><select name="engine" class="fd-select" aria-label="导演来源" ${disabled ? 'disabled' : ''}><option value="ondevice" ${selected === 'ondevice' ? 'selected' : ''}>本机导演</option><option value="configured" ${selected === 'configured' ? 'selected' : ''}>已配置模型</option>${selected?.startsWith('relay:') ? `<option selected value="${escape(selected)}">名创 Al · ${escape(selected.slice(6))}</option>` : ''}</select>${actions.settings ? `<button type="button" class="fd-model-settings" data-fd="settings" aria-label="模型与连接设置" title="模型与连接设置" ${disabled ? 'disabled' : ''}>${slot('sliders-horizontal', 13)}</button>` : ''}</span>`;
  }
  function recipeLabel(id) {
    return recipes.find((x) => x.id === id)?.name || '选择工作配方';
  }
  function recipeButton() {
    return `<button type="button" class="fd-chip-button" data-fd="recipes" ${waiting() ? 'disabled' : ''}>${slot('blocks', 14)}${escape(recipeLabel(draft.recipe || session?.recipe))}${slot('chevron-right', 12)}</button>`;
  }
  function closeRecipe() {
    const dlg = $('.fd-recipe-dialog');
    if (dlg?.open) dlg.close();
    dlg?.remove();
    recipeOpen = false;
  }
  function recipesDialog() {
    closeRecipe();
    const dlg = document.createElement('dialog');
    dlg.className = 'fd-recipe-dialog';
    dlg.setAttribute('aria-label', '选择工作配方');
    root.append(dlg);
    recipeOpen = true;
    const groups = [...new Set(recipes.map((x) => x.category || '通用'))];
    let selectedGroup = recipes.find((x) => x.id === (draft.recipe || session?.recipe))?.category || groups[0];
    const fill = () => {
      dlg.innerHTML = `<header><h2>工作配方</h2>${button('close-recipes', '关闭', 'x', 'small')}</header><nav class="fd-categories">${groups.map((g) => `<button data-recipe-group="${escape(g)}" class="${g === selectedGroup ? 'selected' : ''}">${escape(g)}</button>`).join('')}</nav><div class="fd-recipe-list">${
        recipes
          .filter((r) => (r.category || '通用') === selectedGroup)
          .map(
            (r) =>
              `<button type="button" data-recipe-id="${escape(r.id)}" class="fd-recipe-row ${r.id === (draft.recipe || session?.recipe) ? 'selected' : ''}"><div><strong>${escape(r.name)}</strong><p>${escape(r.description || '')}</p>${Array.isArray(r.steps) && r.steps.length ? `<small>${escape(r.steps.map((v) => plain(v)).join(' → '))}</small>` : ''}</div>${slot('check', 16)}</button>`,
          )
          .join('') || '<p class="fd-muted">当前没有可用的工作配方。</p>'
      }</div>`;
    };
    fill();
    dlg.showModal();
    dlg.addEventListener('cancel', (e) => {
      e.preventDefault();
      closeRecipe();
    });
    dlg.addEventListener('click', async (e) => {
      const group = e.target.closest('[data-recipe-group]'),
        recipe = e.target.closest('[data-recipe-id]');
      if (group) {
        selectedGroup = group.dataset.recipeGroup;
        fill();
      }
      if (recipe) {
        if (inFlight) return;
        const target = recipe.dataset.recipeId;
        if (session) {
          inFlight = 'recipe';
          dlg.inert = true;
          try {
            const next = await api(endpoint + '/recipe', { method: 'POST', body: {recipe: target} });
            if (!alive) return;
            session = next;
          } catch (err) {
            dlg.inert = false;
            notify(err.message);
            return;
          } finally { inFlight = ''; }
        }
        draft.recipe = target;
        remember();
        closeRecipe();
        paint();
      }
    });
  }
  function home() {
    const example = sessions.find((s) => s.id === 'studio-tour');
    const other = sessions.filter((s) => s.id !== 'studio-tour');
    root.innerHTML = `<div class="fd-home">${heading('导演会话', '先讨论简报里的目标和待确认项，再把对话整理成八项文字制作资料。')}
    <div class="fd-entry-grid"><form class="fd-launch" data-form="new"><label for="fd-long"><b>${slot('notebook-pen', 20)}创作简报</b></label><textarea id="fd-long" name="brief" rows="7" maxlength="60000" required placeholder="粘贴完整简报，保留受众、剧情、交付格式、必须出现的元素和待确认事项。">${escape(draft.brief || '')}</textarea>
    <div class="fd-formbar"><div class="fd-tools">${recipeButton()}${engines(draft.engine, !!inFlight)}</div><div class="fd-new-actions"><button class="fd-button primary" type="submit" ${inFlight ? 'disabled' : ''}>${slot('arrow-right', 15)}${inFlight ? '正在建立会话' : '开始导演对话'}</button></div></div><p class="fd-error" role="status" hidden></p></form>
    ${example ? `<button type="button" class="fd-case" data-fd="case"><span class="fd-paper-art" aria-hidden="true"><i></i><i></i><i></i></span><span class="fd-case-tag">${slot('notebook-pen', 14)}文字演示</span><span class="fd-case-main"><strong>${escape(example.title || '工作室的一天')}</strong><b>虚构的三镜创作练习</b></span><span class="fd-case-link">阅读八项文字资料 ${slot('arrow-right', 16)}</span></button>` : ''}</div>
    <section class="fd-recents"><div class="fd-subhead"><h2>我的会话</h2><span>${other.length} 个</span></div>${other.length ? other.map((s) => `<button class="fd-session-row" data-session="${escape(s.id)}"><i>${slot('clapperboard', 18)}</i><span><strong>${escape(s.title || '未命名会话')}</strong><small>${escape(time(s.updated))}</small></span><em>${s.projectId || completeStatus(s.status) ? '已有制作资料' : activeStatus(s.status) ? '制作中' : '创作讨论'}</em>${slot('chevron-right', 14)}</button>`).join('') : '<p class="fd-empty-row">创建会话后，可以在这里接着讨论和修改。</p>'}</section></div>`;
  }
  const packet = () => session?.production || null;
  const shots = () => (Array.isArray(packet()?.shots) ? packet().shots : []);
  const sections = () => (Array.isArray(packet()?.sections) ? packet().sections : []);
  const chosenShot = () => shots()[Math.max(0, Math.min(shotIndex, shots().length - 1))];
  function progress(j, title) {
    if (!j) return '';
    const known=j.progress!=null && Number.isFinite(Number(j.progress));
    const pct = known?Math.max(0, Math.min(100, Number(j.progress))):null,
      err = errorStatus(j.status);
    return `<div class="fd-progress ${err ? 'failed' : ''}"><div><strong>${slot(err ? 'activity' : 'loader-circle', 14)}${escape(title)}</strong><b>${err ? '失败' : known ? Math.round(pct) + '%' : '读取中'}</b></div><progress max="100" ${known?'value="'+pct+'"':''}></progress><p>${escape(err ? j.error || j.detail || '任务失败' : j.detail || j.message || (j.status === 'queued' ? '等待执行' : '处理中'))}</p></div>`;
  }
  function chatPane() {
    const msgs = session.messages || [],
      brief = String(session.brief || ''),
      missing = packet()?.facts || [];
    const messages = msgs.filter((m, i) => !(i === 0 && m.role === 'user' && trim(m.text) === trim(brief)));
    return `<div class="fd-chat-head"><div>${slot('brain-circuit', 18)}<h2>导演对话</h2></div><div class="fd-chat-heading-actions">${button('view-plan', '查看要求', 'list-checks', 'subtle')}${engines(draft.engine || session.engine, waiting())}</div></div>
    <div class="fd-transcript" aria-label="对话记录"><details class="fd-source" ${sourceOpen ? 'open' : ''}><summary>${slot('notebook-pen', 15)}简报原文<span>${brief.length.toLocaleString('zh-CN')} 字</span></summary><div class="fd-prose"><pre class="fd-original">${escape(brief)}</pre></div>${copyLabel(register('original', brief), '复制原文')}</details>
    ${messages.length ? messages.map((m, i) => `<article id="fd-msg-${i}" class="fd-message ${m.role === 'user' ? 'user' : 'assistant'}"><div class="fd-msg-label">${slot(m.role === 'user' ? 'text-cursor-input' : 'aperture', 13)}<b>${m.role === 'user' ? '你' : '导演'}</b><span>${escape(time(m.created))}</span></div><div class="fd-bubble">${prose(m.text)}</div></article>`).join('') : '<div class="fd-chat-note">可以补充目标、指出需要确认的事实，或直接生成八项制作资料。</div>'}
    ${inFlight === 'chat' || session.conversationBusy ? '<div class="fd-thinking" role="status">' + slot('loader-circle', 14) + '导演正在阅读本次补充…</div>' : ''}
    ${missing.length ? `<button type="button" class="fd-facts-link" data-fd="facts">${slot('scan-line', 14)}查看待核事实 <b>${missing.length}</b>${slot('chevron-right', 13)}</button>` : ''}</div>
    <form class="fd-composer" data-form="chat"><textarea name="instruction" rows="3" maxlength="20000" aria-label="导演消息" placeholder="向导演提问，补充事实，或说明想修改的镜头…">${escape(draft.instruction || '')}</textarea><div class="fd-formbar"><div class="fd-chat-controls">${recipeButton()}<label class="fd-role" title="选择同一导演模型本轮答复的岗位视角"><select name="role" aria-label="本轮岗位视角" ${waiting() ? 'disabled' : ''}>${roles.map((r) => `<option ${r === (draft.role || '导演') ? 'selected' : ''}>${r}</option>`).join('')}</select></label></div><button type="submit" class="fd-send" title="发送给导演" aria-label="发送给导演" ${waiting() ? 'disabled' : ''}>${slot('arrow-right', 18)}</button></div></form>`;
  }
  function shotsNav() {
    if (!shots().length) return '';
    return `<div class="fd-shotstrip" aria-label="选择镜头">${shots()
      .map(
        (s, i) =>
          `<button type="button" data-fd-shot="${i}" class="${i === shotIndex ? 'selected' : ''}" aria-current="${i === shotIndex ? 'true' : 'false'}" title="${escape(s.title || '镜头 ' + (i + 1))}">${shotNumber(i)}</button>`,
      )
      .join('')}</div>`;
  }
  function shotTop(s) {
    const extra = s.extras || {},
      times = extra.start != null && extra.end != null ? `${extra.start}–${extra.end} s` : '';
    return `<div class="fd-shot-heading"><span>SHOT / ${shotNumber(shotIndex)}</span><b>${escape(s.title || '镜头 ' + (shotIndex + 1))}</b><small>${escape(times || String(s.duration ?? '—') + ' s')}</small></div>`;
  }
  function row(label, value) {
    if (value == null || value === '') return '';
    return `<div><dt>${escape(label)}</dt><dd>${structured(value)}</dd></div>`;
  }
  function shotSheet() {
    const s = chosenShot();
    if (!s) return '';
    const x = s.extras || {};
    return (
      shotsNav() +
      shotTop(s) +
      `<div class="fd-shot-sheet"><dl class="fd-fields">${row('场景', x.scene)}${row('景别 / 摄影', [x.scale, s.camera].filter(Boolean).join(' · '))}${row('画面', s.description)}${row('动作', x.action)}${row('对白', x.dialogue)}${row('声音', x.sound)}${row('后期', x.post)}${row('连续性', x.continuity)}</dl></div>`
    );
  }
  function prompts() {
    const s = chosenShot();
    if (!s) return '';
    const x = s.extras || {},
      blocks = [
        ['zhKeyframe', '关键帧 · 中文', x.zhKeyframe || s.prompt],
        ['enKeyframe', 'Keyframe · English', x.enKeyframe],
        ['zhVideo', '视频运动 · 中文', x.zhVideo],
        ['enVideo', 'Motion · English', x.enVideo],
        ['negative', '负面约束', x.negative],
      ];
    return (
      shotsNav() +
      shotTop(s) +
      `<div class="fd-prompts">${blocks.map(([id, title, value]) => `<article><header><strong>${escape(title)}</strong>${value ? copyLabel(register('prompt-' + id, value), '复制') : ''}</header><p lang="${id.startsWith('en') ? 'en' : 'zh-CN'}">${escape(plain(value) || '此镜尚未提供该项提示。')}</p></article>`).join('')}</div>`
    );
  }
  function soundSheet() {
    const s = chosenShot();
    if (!s) return '';
    const x = s.extras || {},
      voice = s.voiceover || x.dialogue || '',
      caption = x.subtitle || s.subtitle || voice;
    return (
      shotsNav() +
      shotTop(s) +
      `<dl class="fd-fields">${row('说话人', x.speaker)}${row('表演语气', x.emotion)}${row('配音稿', voice)}${row('声音设计', x.sound)}${row('字幕文本', caption)}</dl>${voice ? copyLabel(register('voice', voice), '复制本镜配音') : ''}`
    );
  }
  function currentPlan() {
    const plan = session.plan || {requirements: [], skills: [], turnCount: 0};
    const source = (r) => r.turn == null ? '<small>手动指定</small>' : `<button class="fd-evidence" type="button" data-origin="${Number(r.turn)}" title="${escape(r.source)}">${r.turn ? '第 ' + r.turn + ' 条消息' : '简报原文'} ${slot('chevron-right', 12)}</button>`;
    return `<div class="fd-plan"><header><h2>当前工作要求</h2><span>${plan.turnCount ? '已读 ' + plan.turnCount + ' 条后续消息' : '来自初始简报'}</span></header>
      <h3>已识别规格</h3>${plan.requirements.length ? `<dl class="fd-specs">${plan.requirements.map(r => `<div><dt>${escape(r.label)}</dt><dd>${escape(r.value)}${r.previous ? `<small class="fd-prev">前一版 · ${escape(r.previous)}</small>` : ''}</dd>${source(r)}</div>`).join('')}</dl>` : '<p>可以在对话里指定片长、画幅或需要保持一致的名称。</p>'}
      <h3>${plan.mode === 'auto' ? '自动搭配的技能' : '手动指定的技能'}</h3>
      ${plan.skills.length ? `<ul class="fd-skills-used">${plan.skills.map(r => `<li><div><strong>${escape(r.name)}</strong>${source(r)}</div>${r.turn != null ? `<p>${escape(r.source)}</p>` : ''}</li>`).join('')}</ul>` : '<p>还没有匹配到具体技能。可以补充题材、交付要求，或手动选择。</p>'}
      </div>`;
  }
  function viewPlan() {
    const dlg = document.createElement('dialog');
    dlg.className = 'fd-recipe-dialog fd-plan-dialog';
    dlg.setAttribute('aria-label','当前工作要求');
    dlg.innerHTML = `<header><strong>会话记录</strong><button type="button" data-close-plan aria-label="关闭">${slot('x',18)}</button></header>` + currentPlan();
    root.append(dlg);
    dlg.addEventListener('close', () => dlg.remove());
    dlg.querySelector('[data-close-plan]').onclick = () => dlg.close();
    dlg.showModal();
  }
  function showOrigin(turn) {
    root.querySelector('.fd-plan-dialog')?.close();
    if (mobileView !== 'chat') { mobileView = 'chat'; paint(); }
    const source = turn === 0 ? $('.fd-source') : root.querySelectorAll('.fd-message.user')[turn-1];
    if (!source) return;
    if (turn === 0) source.open = true;
    source.scrollIntoView({block:'center',behavior:'smooth'});
    source.classList.add('fd-evidence-highlight');
    setTimeout(() => source.classList.remove('fd-evidence-highlight'), 1600);
  }
  function packetView() {
    const pack = packet();
    if (!pack) {
      return `<div class="fd-session-plan">${currentPlan()}<footer><div><strong>八项文字制作资料</strong><p>按当前要求整理剧本、分镜和待核事实。</p></div>
      <button class="fd-button primary" data-fd="produce" ${waiting() ? 'disabled' : ''}>${slot('notebook-pen',15)}生成文字资料</button></footer></div>`;

    }
    const ss = sections(),
      current = ss[tab] || {},
      title = current.title || headings[tab],
      body = read(current, 'body', 'content', 'text', 'markdown'),
      hasShots = shots().length > 0,
      custom = hasShots && [3, 4, 5].includes(tab);
    const details = tab === 3 ? shotSheet() : tab === 4 ? prompts() : tab === 5 ? soundSheet() : '';
    const facts = tab === 6 && Array.isArray(pack.facts) && pack.facts.length ? pack.facts : null;
    const showFacts = facts && (!body || !facts.every((v) => plain(body).includes(plain(v))));
    const copy = plain(body) || (showFacts ? plain(facts) : '');
    return `<nav class="fd-deliverables" aria-label="制作包八项交付">${ids.map((_, i) => `<button type="button" data-fd-tab="${i}" class="${i === tab ? 'selected' : ''}" aria-current="${i === tab ? 'page' : 'false'}">${slot(glyphs[i], 15)}${short[i]}</button>`).join('')}</nav>
      <div class="fd-document" tabindex="0"><div class="fd-doc-head"><div><small>制作资料　/　${String(tab + 1).padStart(2, '0')}</small><h2>${escape(title)}</h2></div>${copy ? copyLabel(register('section', copy), '复制本项') : ''}</div>
      ${custom ? details : ''}${showFacts ? `<div class="fd-facts">${facts.map((f) => `<div>${slot('scan-line', 15)}${structured(f)}</div>`).join('')}</div>` : ''}
      ${body ? (custom ? `<details class="fd-section-source"><summary>查看本项完整原文</summary>${structured(body)}</details>` : structured(body)) : !custom && !showFacts ? '<p class="fd-muted">本版制作包中尚无此项内容。</p>' : ''}</div>`;
  }
  function mediaSummary() {
    return packet()
      ? `<div class="fd-production-meta">${stamp('文字资料')}<span>${shots().length} 镜</span><span>八项交付</span>${packet().model ? `<span title="生成本版文字的模型">${escape(packet().model)}</span>` : ''}</div>`
      : '';
  }
  function sessionPage() {
    const pack = packet(),
      title = session.title || pack?.title || '导演会话';
    root.innerHTML = `<div class="fd-session"><header class="fd-session-head"><div class="fd-breadcrumb"><button title="所有导演会话" aria-label="所有导演会话" data-fd="back">${slot('chevron-left', 18)}</button><span></span><div><small>导演会话</small><h1>${escape(title)}</h1></div></div>
      <div class="fd-session-actions">${location.pathname.startsWith('/framehouse/') ? button('native-canvas', '把当前版本送入无限画布', 'workflow', 'primary') : ''}${pack ? `<a class="fd-button" href="${location.pathname.startsWith('/framehouse/') ? '/framehouse' : ''}${endpoint}/download" download>${slot('download', 15)}<span>下载文字包</span></a>` : ''}${session.projectId ? button('canvas', '进入画布', 'workflow', 'primary') : ''}</div></header>
      <div class="fd-mobile-tabs"><button data-fd="mobile-chat" class="${mobileView === 'chat' ? 'selected' : ''}">导演对话</button><button data-fd="mobile-packet" class="${mobileView === 'packet' ? 'selected' : ''}">${pack ? '制作包' : '当前要求'}</button></div>
      <div class="fd-duo mobile-${mobileView}"><aside class="fd-chat">${chatPane()}</aside><section class="fd-packet"><div class="fd-packet-head"><div><h2>${slot('notebook-pen', 17)}${pack ? '制作包' : '会话工作单'}</h2>${mediaSummary()}</div>
      ${pack ? `<button type="button" class="fd-button subtle" data-fd="produce" ${waiting() ? 'disabled' : ''}>${slot('refresh-cw', 14)}根据对话更新</button>` : ''}</div>
      <div class="fd-jobs">${activeJob() || errorStatus(job?.status) ? progress(job, '文字包任务') : ''}</div>
      <div class="fd-packet-body">${packetView()}</div></section></div><p class="fd-error" role="status" hidden></p></div>`;
  }
  function paint(options = {}) {
    if (!alive) return;
    const chatScroll = $('.fd-transcript')?.scrollTop ?? null,
      docScroll = $('.fd-document')?.scrollTop ?? 0;
    sourceOpen = $('.fd-source')?.open ?? sourceOpen;
    const prevFocus = root.contains(document.activeElement) ? document.activeElement : null,
      focusName = prevFocus?.name;
    const range =
      focusName && /TEXTAREA|INPUT/.test(prevFocus.tagName)
        ? [prevFocus.selectionStart, prevFocus.selectionEnd]
        : null;
    copybook = {};
    if (session) sessionPage();
    else home();
    const chat = $('.fd-transcript');
    if (chat) chat.scrollTop = options.chatEnd || chatScroll === null ? chat.scrollHeight : chatScroll;
    const doc = $('.fd-document');
    if (doc) doc.scrollTop = options.docTop ? 0 : docScroll;
    if (focusName && range && !options.blur) {
      const input = root.querySelector('[name="' + focusName + '"]');
      if (input) {
        input.focus({ preventScroll: true });
        input.setSelectionRange(...range);
      }
    }
    if (loadError) showError(loadError);
  }
  async function reloadSession() {
    const next = await api(endpoint);
    if (!alive) return;
    session = next;
    paint({ chatEnd: true });
  }
  async function refreshChat() {
    if (!alive || !session?.conversationBusy) return;
    try {
      const fresh = await api(endpoint);
      if (!alive) return;
      session = fresh;
      if (!session.conversationBusy) {
        paint({ chatEnd: true });
        return;
      }
    } catch {
      if (!alive) return;
    }
    chatTimer = setTimeout(refreshChat, 1500);
  }
  async function poll(id) {
    if (!alive || !id) return;
    try {
      const j = await api('/api/jobs/' + encode(id));
      if (!alive) return;
      job = j;
      if (completeStatus(j.status) || errorStatus(j.status)) {
        await reloadSession();
        if (alive && completeStatus(j.status)) notify('八项文字制作资料已完成');
        return;
      }
      const wrap = $('.fd-jobs');
      if (wrap) wrap.innerHTML = progress(j, '文字包任务');
      jobTimer = setTimeout(() => poll(id), 1000);
    } catch (e) {
      if (!alive) return;
      showError('暂时未读取到任务状态，正在重试。' + e.message);
      jobTimer = setTimeout(() => poll(id), 2600);
    }
  }
  function ask(title, html, onSubmit) {
    const dlg = document.createElement('dialog');
    dlg.className = 'fd-recipe-dialog fd-ask';
    dlg.setAttribute('aria-label', title);
    dlg.innerHTML = `<header><h2>${escape(title)}</h2><button type="button" aria-label="关闭" data-dismiss>${slot('x', 18)}</button></header><form>${html}<p class="fd-error" role="status" hidden></p></form>`;
    root.append(dlg);
    dlg.showModal();
    const form = dlg.querySelector('form');
    const dismiss = () => {
      dlg.close();
      dlg.remove();
    };
    dlg.querySelector('[data-dismiss]').onclick = dismiss;
    dlg.addEventListener('cancel', (e) => {
      if (form.inert) e.preventDefault();
      else dlg.remove();
    });
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (form.inert || !form.reportValidity()) return;
      form.inert = true;
      dlg.querySelector('[data-dismiss]').disabled = true;
      try {
        await onSubmit(new FormData(form));
        dismiss();
      } catch (err) {
        form.inert = false;
        dlg.querySelector('[data-dismiss]').disabled = false;
        const n = form.querySelector('.fd-error');
        n.hidden = false;
        n.textContent = err.message;
      }
    });
    return dlg;
  }
  function recipeID() {
    return (
      draft.recipe || session?.recipe || (recipes.find((r) => r.id === 'auto') || recipes[0])?.id || ''
    );
  }
  async function createSession(form) {
    if (inFlight) return;
    const brief = form.elements.brief.value.trim();
    if (!brief) {
      form.elements.brief.focus();
      return;
    }
    draft.brief = brief;
    draft.engine = form.elements.engine.value;
    remember();
    loadError = '';
    inFlight = 'create';
    paint();
    try {
      const created = await api('/api/director', {
        method: 'POST',
        body: { brief, engine: draft.engine, recipe: recipeID() },
      });
      if (!created?.id) throw Error('服务器没有返回会话编号。');
      draft.brief = '';
      remember();
      if (alive) goSession(created.id);
    } catch (e) {
      if (alive) {
        inFlight = '';
        loadError = e.message;
        paint();
      }
    }
  }
  async function sendChat(form) {
    if (waiting()) return;
    const instruction = form.elements.instruction.value.trim(),
      role = roles.includes(form.elements.role?.value) ? form.elements.role.value : '导演';
    if (!instruction) {
      form.elements.instruction.focus();
      return;
    }
    draft.instruction = instruction;
    remember();
    inFlight = 'chat';
    loadError = '';
    paint({ chatEnd: true });
    try {
      const next = await api(endpoint + '/chat', {
        method: 'POST',
        body: {
          instruction: role === '导演' ? instruction : '@' + role + ' ' + instruction,
          engine: draft.engine,
          recipe: recipeID(),
        },
      });
      if (!alive) return;
      session = next;
      if (draft.instruction === instruction) draft.instruction = '';
      if (draft.role === role) draft.role = '导演';
      remember();
      inFlight = '';
      paint({ chatEnd: true });
    } catch (e) {
      if (!alive) return;
      inFlight = '';
      loadError = e.message;
      paint();
    }
  }
  async function produce(extra = '') {
    if (waiting()) return;
    inFlight = 'produce';
    loadError = '';
    paint();
    try {
      const j = await api(endpoint + '/produce', {
        method: 'POST',
        body: { engine: draft.engine, recipe: recipeID(), instruction: extra },
      });
      if (!alive) return;
      job = j;
      inFlight = '';
      mobileView = 'packet';
      paint();
      clearTimeout(jobTimer);
      poll(j.id);
    } catch (e) {
      if (alive) {
        inFlight = '';
        loadError = e.message;
        paint();
      }
      throw e;
    }
  }
  function produceClick() {
    if (!packet()) {
      produce().catch(() => {});
      return;
    }
    ask(
      '更新制作包',
      `<p>将简报和已发送的对话合成新一版八项制作资料。</p><label>本轮制作要求 <small>可选</small><textarea rows="3" name="notes" placeholder="例如：保留工业流程的原有事实，第 3 镜调整为近景。"></textarea></label><button type="submit" class="fd-button primary">${slot('refresh-cw', 15)}开始更新</button>`,
      (data) => produce(String(data.get('notes') || '').trim()),
    );
  }
  async function copyValue(k) {
    const str = copybook[k];
    if (!str) return;
    try {
      if (!navigator.clipboard?.writeText) throw Error();
      await navigator.clipboard.writeText(str);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = str;
      ta.style.cssText = 'position:fixed;opacity:0;pointer-events:none';
      root.append(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      if (!ok) throw Error('浏览器未授予复制权限，请选中文字手动复制。');
    }
    notify('已复制');
  }
  function switchTab(i) {
    tab = Math.max(0, Math.min(7, i));
    mobileView = 'packet';
    paint({ docTop: true });
  }
  function selectShot(i) {
    shotIndex = Math.max(0, Math.min(shots().length - 1, i));
    paint({ docTop: true });
    $('.fd-shotstrip .selected')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  root.addEventListener(
    'click',
    async (e) => {
      const origin = e.target.closest('[data-origin]');
      if (origin) { showOrigin(Number(origin.dataset.origin)); return; }
      const sessionRow = e.target.closest('[data-session]'),
        tabButton = e.target.closest('[data-fd-tab]'),
        shotButton = e.target.closest('[data-fd-shot]');
      if (sessionRow) {
        goSession(sessionRow.dataset.session);
        return;
      }
      if (tabButton) {
        switchTab(Number(tabButton.dataset.fdTab));
        return;
      }
      if (shotButton) {
        selectShot(Number(shotButton.dataset.fdShot));
        return;
      }
      const button = e.target.closest('[data-fd]');
      if (!button) return;
      try {
        switch (button.dataset.fd) {
          case 'back':
            goHome();
            break;
          case 'case':
            goSession('studio-tour');
            break;
          case 'recipes':
            recipesDialog();
            break;
          case 'close-recipes':
            closeRecipe();
            break;
          case 'mobile-chat':
            mobileView = 'chat';
            paint();
            break;
          case 'mobile-packet':
            mobileView = 'packet';
            paint();
            break;
          case 'view-plan':
            viewPlan();
            break;
          case 'produce':
            produceClick();
            break;
          case 'facts':
            switchTab(6);
            break;
          case 'native-canvas': {
            button.disabled = true;
            try { const result = await api(endpoint + '/canvas', {method:'POST', body:{}}); window.location.assign(result.url); }
            finally { button.disabled = false; }
            break;
          }
          case 'canvas':
            if (session?.projectId) actions.go?.('project/' + encode(session.projectId));
            break;
          case 'settings':
            actions.settings?.();
            break;
          case 'copy':
            copyValue(button.dataset.copy).catch((e) => notify(e.message));
            break;
          case 'retry':
            start().catch((e) => showError(e.message));
            break;
        }
      } catch (e) {
        showError(e.message);
      }
    },
    { signal },
  );
  root.addEventListener(
    'submit',
    (e) => {
      if (!e.target.dataset.form) return;
      e.preventDefault();
      const f = e.target;
      if (f.dataset.form === 'new') createSession(f);
      if (f.dataset.form === 'chat') sendChat(f);
    },
    { signal },
  );
  root.addEventListener(
    'input',
    (e) => {
      if (['brief', 'instruction', 'engine', 'role'].includes(e.target.name)) {
        draft[e.target.name] = e.target.value;
        remember();
      }
    },
    { signal },
  );
  root.addEventListener(
    'keydown',
    (e) => {
      if (
        e.isComposing ||
        !(e.ctrlKey || e.metaKey) ||
        e.key !== 'Enter' ||
        !e.target.closest('form[data-form]')
      )
        return;
      e.preventDefault();
      e.target.closest('form').requestSubmit();
    },
    { signal },
  );
  async function start() {
    clearTimeout(jobTimer);
    root.innerHTML =
      '<div class="fd-loading" role="status">' + slot('loader-circle', 20) + '正在打开导演工作区…</div>';
    try {
      const [r, data] = await Promise.all([api('/api/recipes'), api(sessionId ? endpoint : '/api/director')]);
      if (!alive) return;
      recipes = Array.isArray(r) ? r : [];
      loadError = '';
      if (sessionId) {
        session = data;
        if (!savedEngine) draft.engine = session.engine || 'ondevice';
        draft.recipe = session.recipe;
        mobileView = packet() || session.jobId ? 'packet' : 'chat';
        job = session.jobId ? await get('/api/jobs/' + encode(session.jobId), null) : null;
        if (!alive) return;
        paint({ chatEnd: true, docTop: true });
        if (!job && session.jobId && activeStatus(session.status))
          job = { id: session.jobId, status: session.status, detail: '读取任务进度…' };
        if (activeJob()) poll(job.id);
        if (session.conversationBusy) refreshChat();
      } else {
        sessions = Array.isArray(data) ? data : [];
        if (!draft.recipe) draft.recipe = (recipes.find((r) => r.id === 'auto') || recipes[0])?.id || '';
        paint();
      }
    } catch (e) {
      if (!alive) return;
      root.innerHTML = `<div class="fd-loadfail">${slot('activity', 24)}<p>${escape(e.message || '无法打开导演工作区。')}</p>${button('retry', '重新载入', 'refresh-cw')}${sessionId ? button('back', '返回会话', 'chevron-left') : ''}</div>`;
    }
  }
  const savedEngine = getDraft(storageKey).engine;
  if (!sessionId) {
    if (actions.defaultRecipe)
      draft.recipe = actions.defaultRecipe;
    if (actions.brief) draft.brief = actions.brief;
  }
  await start();
  return { dispose };
}
