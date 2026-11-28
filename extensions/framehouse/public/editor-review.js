const names = {
  title: '镜头名称',
  description: '画面描述',
  camera: '摄影 / 运镜',
  duration: '时长（秒）',
  prompt: '画面提示词',
  voiceover: '旁白 / 台词',
  trimStart: '素材入点（秒）',
};

function timeLabel(date) {
  const parsed = new Date(date);
  return Number.isFinite(parsed.getTime())
    ? new Intl.DateTimeFormat('zh-CN', {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }).format(parsed)
    : '';
}

export function createReviewTools({
  getProject,
  getShot,
  modelAvailable,
  api,
  flush,
  showModal,
  closeModal,
  esc,
  setBusy,
  applyProject,
  toast,
}) {
  const endpoint = () => '/api/projects/' + encodeURIComponent(getProject().id);
  const message = (dialog, txt, isError = false) => {
    const note = dialog.querySelector('.fh-msg');
    if (note) {
      note.hidden = !txt;
      note.textContent = txt;
      note.classList.toggle('issue', isError);
    }
  };
  async function request(dialog, label, task) {
    if (dialog.dataset.pending === 'true') return;
    dialog.dataset.pending = 'true';
    setBusy(true);
    const controls = dialog.querySelector('.fh-review-controls');
    if (controls) controls.inert = true;
    message(dialog, label);
    try {
      await task();
    } catch (e) {
      message(dialog, e.message || '请求失败', true);
    } finally {
      dialog.dataset.pending = '';
      if (controls) controls.inert = false;
      setBusy(false);
    }
  }
  function proposalForm(prior = {}) {
    const selected = getShot(),
      p = getProject();
    if (!p.shots.length) {
      toast('请先添加镜头再改稿。');
      return;
    }
    const d = showModal(
      '按要求改稿',
      `<form class="fh-form fh-review-controls">
      <label class="fh-field"><span>导演指令</span><textarea name="instruction" rows="3" maxlength="8000" required placeholder="例如：旁白改为「我们终于抵达」，镜头时长改成 3 秒">${esc(prior.instruction || '')}</textarea></label>
      <div class="fh-review-pair"><label class="fh-field"><span>改稿范围</span><select name="shotId">
      ${selected ? `<option value="${esc(selected.id)}">当前镜头 · ${esc(selected.title)}</option>` : ''}<option value="">整部片</option></select></label>
      <label class="fh-field"><span>改稿方式</span><select name="provider"><option value="local">本地规则</option><option value="model" ${modelAvailable() ? '' : 'disabled'}>模型导演${modelAvailable() ? '' : ' · 未配置'}</option></select></label></div>
      <footer class="fh-dlgfoot"><button class="fh-btn" type="button" data-ed="close-modal">取消</button><button type="submit" class="fh-btn primary">生成改稿建议</button></footer></form><p class="fh-msg" role="status" hidden></p>`,
    );
    const form = d.querySelector('form');
    if (Object.hasOwn(prior, 'shotId')) form.elements.shotId.value = prior.shotId;
    if (prior.provider === 'model' && modelAvailable()) form.elements.provider.value = 'model';
    form.elements.instruction.focus();
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      if (!form.reportValidity()) return;
      const instruction = form.elements.instruction.value.trim();
      if (!instruction) {
        message(d, '请写下这次要改的内容。', true);
        return;
      }
      const args = { instruction, shotId: form.elements.shotId.value, provider: form.elements.provider.value };
      request(d, '正在生成改稿建议…', async () => {
        await flush();
        const revision = getProject().revision;
        const proposal = await api(endpoint() + '/proposals', { method: 'POST', body: { revision, ...args } });
        if (d.isConnected) reviewProposal(proposal, args);
      });
    });
  }
  function reviewProposal(proposal, args) {
    const changes = proposal.changes || [];
    const d = showModal(
      '审阅改稿建议',
      `<div class="fh-review-controls"><p class="fh-muted">${esc(proposal.summary || '请选择需要应用的改动。')}</p>
      ${
        changes.length
          ? `<div class="fh-review-selection"><label class="fh-check"><input type="checkbox" data-all checked> 全选</label><span data-selected></span></div>
      <ol class="fh-diffs">${changes
        .map(
          (
            c,
            i,
          ) => `<li><label class="fh-check"><input type="checkbox" value="${i}" name="change" checked><b>${esc(c.title || '镜头')}</b><span>${esc(names[c.field] || c.field)}</span></label><div class="fh-compare">
        <div><small>原内容</small><p>${esc(String(c.before ?? '') || '（空）')}</p></div><div><small>建议改为</small><p>${esc(String(c.after ?? '') || '（空）')}</p></div></div></li>`,
        )
        .join('')}</ol>`
          : '<p class="fh-muted">本次没有可选改动。可以细化指令后重新生成。</p>'
      }
      <footer class="fh-dlgfoot"><button class="fh-btn" data-back>调整指令</button><button class="fh-btn primary" data-apply ${changes.length ? '' : 'disabled'}>应用选中改动</button></footer></div><p class="fh-msg" role="status" hidden></p>`,
      'wide',
    );
    const all = d.querySelector('[data-all]'),
      items = Array.from(d.querySelectorAll('[name="change"]')),
      btn = d.querySelector('[data-apply]');
    function selected() {
      return items.filter((i) => i.checked).map((i) => Number(i.value));
    }
    function update() {
      if (!all) return;
      const count = selected().length;
      all.checked = count === items.length;
      all.indeterminate = count > 0 && count < items.length;
      btn.disabled = count === 0;
      d.querySelector('[data-selected]').textContent = `已选 ${count} / ${items.length} 项`;
    }
    all?.addEventListener('change', () => {
      items.forEach((input) => {
        input.checked = all.checked;
      });
      update();
    });
    items.forEach((i) => i.addEventListener('change', update));
    update();
    d.querySelector('[data-back]').onclick = () => proposalForm(args);
    btn.onclick = () =>
      request(d, '正在应用改稿…', async () => {
        const indices = selected();
        if (!indices.length) return;
        await flush();
        if (getProject().revision !== proposal.revision) throw Error('项目版本已变化，请重新生成建议。');
        const next = await api(endpoint() + '/proposals/' + encodeURIComponent(proposal.id) + '/apply', {
          method: 'POST',
          body: { revision: proposal.revision, indices },
        });
        closeModal();
        applyProject(next);
        toast('已应用 ' + indices.length + ' 项改动');
      });
  }
  async function versions() {
    const d = showModal(
      '版本历史',
      '<p class="fh-msg" role="status">正在读取项目版本…</p><div class="fh-versions"></div>',
    );
    try {
      await flush();
      const rows = await api(endpoint() + '/versions');
      if (!d.isConnected) return;
      message(d, '');
      const current = getProject().revision;
      const list = d.querySelector('.fh-versions');
      list.innerHTML = rows.length
        ? rows
            .map(
              (v, i) =>
                `<div class="fh-version"><span class="fh-rev">v${esc(v.revision)}</span><div><strong>${esc(v.reason || v.title || '保存项目')}</strong><small>${esc(timeLabel(v.updated))}　·　${esc(v.count ?? 0)} 镜</small></div>${v.revision === current ? '<span class="fh-current">当前版本</span>' : `<button class="fh-btn" data-index="${i}">恢复</button>`}</div>`,
            )
            .join('')
        : '<p class="fh-muted">还没有可以恢复的版本。</p>';
      list.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-index]');
        if (btn) confirmRestore(rows[Number(btn.dataset.index)]);
      });
    } catch (e) {
      message(d, e.message, true);
    }
  }
  function confirmRestore(v) {
    const current = getProject().revision;
    const d = showModal(
      '恢复历史版本',
      `<div class="fh-review-controls"><p class="fh-muted">将「${esc(v.title || getProject().title)}」的 v${esc(v.revision)} 内容恢复为一个新版本。当前 v${esc(current)} 仍可在历史中找到。</p>
      <div class="fh-version"><span class="fh-rev">v${esc(v.revision)}</span><div><strong>${esc(v.reason || '恢复目标')}</strong><small>${esc(timeLabel(v.updated))}　·　${esc(v.count ?? 0)} 镜</small></div></div>
      <footer class="fh-dlgfoot"><button class="fh-btn" data-back>返回历史</button><button class="fh-btn primary" data-restore>确认恢复</button></footer></div><p class="fh-msg" role="status" hidden></p>`,
    );
    d.querySelector('[data-back]').onclick = versions;
    d.querySelector('[data-restore]').onclick = () =>
      request(d, '正在恢复项目…', async () => {
        const next = await api(endpoint() + '/versions/' + encodeURIComponent(v.revision) + '/restore', {
          method: 'POST',
          body: { revision: current },
        });
        closeModal();
        applyProject(next);
        toast('已从 v' + v.revision + ' 恢复到新版本 v' + next.revision);
      });
  }
  return { proposalForm, versions };
}
