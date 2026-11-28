const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const title = { libtv:'LibTV', relay:'名创 Al' };
const kinds = {chat:'文字',text:'文字',scriptText:'剧本',scriptImage:'剧本图片',image:'图片',video:'视频',audio:'音频'};
const link = (url, label) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`;
const when = value => value ? new Date(value).toLocaleString('zh-CN', {hour12:false}) : '尚未取得记录';

export async function openProviders(root, api, useDirector) {
  if (!document.querySelector('#provider-style')) {
    const css=document.createElement('link'); css.id='provider-style'; css.rel='stylesheet'; css.href=new URL('./providers.css',import.meta.url).href; document.head.append(css);
  }
  root.className='fh-providers';
  root.innerHTML='<h1>共享模型与积分</h1><p role="status">正在读取已绑定账户…</p>';
  try {
    const [data,runs]=await Promise.all([api('/api/providers'),api('/api/providers/runs')]);
    const models=[['libtv',data.libModels],['relay',data.relayModels]].flatMap(([source,r]) => (r.value || []).map(m=>({...m,source})));
    const lib=data.libtv.value, relay=data.relay.value;
    let selected=null,parent='',attempt=null,visible=[],detailSeq=0,log=runs,skillChoice=null;
    root.innerHTML=`<header><h1>共享模型与积分</h1><p>创作由所选服务商从绑定账户结算。充值和账单链接需要账户所有者在官网登录。</p></header>
    <div class="fh-wallets"><article><small>LIBTV · 个人账户 ${esc(lib?.suffix || '')}</small><strong>${esc(lib?.balance?.toLocaleString('zh-CN') ?? '—')} <em>积分</em></strong><p>网页核对 · ${esc(when(lib?.observedAt))} · ${data.libtv.stale?'身份待刷新':'已核验绑定'}</p><div>${link('https://www.liblib.tv/','官网余额与充值')} ${link('https://www.liblib.tv/skill','Agent 与技能')}</div></article>
    <article><small>名创 Al · 设备接入</small><strong>${esc(relay?.balance ?? '—')} <em>可用积分</em></strong><p>${data.relay.stale?'最近成功记录':'官方接口'} · ${esc(when(data.relay.at && data.relay.at*1000))}</p><div>${link('https://k.token6688.com/zh-CN/console','官网充值')} ${link('https://k.token6688.com/zh-CN/console/ledger','官方账单')} ${link('https://k.token6688.com/zh-CN/agents/chat','官方 Agent')}</div></article></div>
    <div class="fh-p-tabs" role="group" aria-label="共享服务"><button data-tab="models" aria-pressed="true">模型目录 <b>${models.length}</b></button><button data-tab="skills">官方技能</button><button data-tab="agent">LibTV 文字 Agent</button><button data-tab="runs">提交记录</button></div>
    <section data-pane="models"><div class="fh-filters"><input name="q" type="search" placeholder="搜索模型名称或 ID" aria-label="搜索模型"><select name="source" aria-label="模型来源"><option value="">全部服务商</option><option value="libtv">LibTV</option><option value="relay">名创 Al</option></select><select name="kind" aria-label="模型类型"><option value="">全部类型</option>${[...new Set(models.map(m=>kinds[m.kind] || m.kind))].map(k=>`<option>${esc(k)}</option>`).join('')}</select></div><div class="fh-count" role="status"></div><div class="fh-mlist"></div></section>
    <section data-pane="skills" hidden><form class="fh-filters"><input name="skillQuery" placeholder="输入任务或技能名称" aria-label="技能搜索词"><select name="vendor"><option value="libtv">LibTV 公开技能</option><option value="relay">名创收藏与自建技能</option></select><button>搜索技能</button></form><div class="fh-slist"></div></section>
    <section data-pane="agent" hidden><h2>LibTV 文字 Agent</h2><p>可粘贴长简报，让 Agent 选技能，也可以从提交记录继续同一会话。每轮对话可能消耗 LibTV 积分。</p><button data-launch>输入需求</button></section>
    <section data-pane="runs" hidden><h2>我的提交</h2><div class="fh-runs"></div></section>
    <dialog class="fh-dialog"><div class="fh-dialog-head"><h2></h2><button aria-label="关闭" data-close>×</button></div><div class="fh-detail"></div><form class="fh-submit" hidden><p class="fh-billing"></p><div class="fh-params"></div><label>需求<textarea maxlength="60000" rows="6" required></textarea></label><button class="fh-primary" type="submit">确认使用共享积分并提交</button></form><p class="fh-msg" role="status"></p></dialog>`;
    const $=s=>root.querySelector(s),dialog=$('dialog');
    function selectTab(id){root.querySelectorAll('[data-pane]').forEach(p=>p.hidden=p.dataset.pane!==id);root.querySelectorAll('[data-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tab===id)));if(id==='runs') drawRuns();}
    function cards(){
      const q=$('[name=q]').value.trim().toLowerCase(), src=$('[name=source]').value, kind=$('[name=kind]').value;
      visible=models.filter(m=>(!src||src===m.source)&&(!kind||kind===(kinds[m.kind]||m.kind))&&(!q||(m.id+' '+m.name).toLowerCase().includes(q)));
      $('.fh-count').textContent=`${visible.length} 个模型${data.libModels.stale||data.relayModels.stale?' · 部分目录显示缓存':''}`;
      $('.fh-mlist').innerHTML=visible.map((m,i)=>`<button data-model="${i}"><span>${esc(title[m.source])} · ${esc(kinds[m.kind] || m.kind)}</span><strong>${esc(m.name)}</strong><small>${esc(m.id)}</small></button>`).join('') || '<p>没有符合条件的模型。</p>';
    }
    function drawRuns(){$('.fh-runs').innerHTML=log.map((r,i)=>`<article><b>${esc(title[r.source])} · ${esc(r.model || '文字 Agent')}</b> <span>${esc(r.state)} · ${esc(when(1000*r.created))}</span><button data-refresh="${i}">查看进度</button>${r.kind==='agent' ? `<button data-continue="${i}">继续对话</button>` : ''}<div class="fh-reply">${esc(r.reply)}</div>${(r.outputs || []).map((u,n)=>link(esc(u),"打开结果 "+(n+1))).join(" ")}</article>`).join('') || '<p>还没有从这里提交的任务。</p>';}
    async function composer(m,previous='',skill=null){
      detailSeq++; selected=m;parent=previous;attempt=null;skillChoice=skill;$('.fh-msg').textContent='';$('.fh-detail').textContent=skill ? '已选技能 · '+skill.name : '';
      $('.fh-dialog h2').textContent=m.name;$('.fh-submit').hidden=false;$('.fh-submit textarea').value='';
      $('.fh-billing').textContent=m.kind==='agent'?'只提交文字规划，本轮由 LibTV 账户按用量结算。':`本次将创建${kinds[m.kind]}任务，费用由${title[m.source]}账户结算。`;
      const box=$('.fh-params');box.replaceChildren();
      if(!dialog.open) dialog.showModal();$('.fh-submit textarea').focus();
      if(m.kind!=='agent'){
        const seq=detailSeq;
        try {const params=await api('/api/providers/controls?'+new URLSearchParams({source:m.source,id:m.id}));
          if(seq!==detailSeq)return;
          for(const [key,spec] of Object.entries(params)){
            const label=document.createElement('label'), select=document.createElement('select');
            label.textContent=spec.label+' ';select.dataset.param=key;select.add(new Option('官方默认',''));
            for(const v of spec.choices)select.add(new Option(String(v),JSON.stringify(v)));
            label.append(select);box.append(label);
          }
        }catch(err){if(seq===detailSeq)$('.fh-msg').textContent=err.message;}
      }
    }
    async function modelDetail(m){
      const seq=++detailSeq; selected=m;$('.fh-msg').textContent='';$('.fh-submit').hidden=true;$('.fh-dialog h2').textContent=m.name;$('.fh-detail').textContent='正在读取官方模型参数…';dialog.showModal();
      const action=m.ready && m.kind==='chat' ? '<button data-direct>用于长简报导演 · 按用量结算</button>' : m.ready && ['image','audio','video'].includes(m.kind) ? '<button data-compose>填写生成需求</button>':'';
      try { const detail=await api('/api/providers/model?'+new URLSearchParams({source:m.source,id:m.id}));
        if(seq!==detailSeq)return;$('.fh-detail').innerHTML=`<p>${esc(m.description)}</p>${action}<details><summary>官方参数</summary><pre>${esc(JSON.stringify(detail,null,2))}</pre></details>`;
      } catch(e) { if(seq===detailSeq) $('.fh-detail').innerHTML=`<p>${esc(e.message)}</p>${action}`; }
    }
    let skills=[];
    const agent={kind:'agent',source:'libtv',model:'',name:'LibTV 文字 Agent'};
    root.addEventListener('input',e=>{if(e.target.closest('[data-pane=models]'))cards();});
    root.addEventListener('click',async e=>{
      const b=e.target.closest('button');if(!b)return;
      if(b.dataset.tab)selectTab(b.dataset.tab);
      if('close' in b.dataset){detailSeq++;dialog.close();}
      if('model' in b.dataset)await modelDetail(visible[Number(b.dataset.model)]);
      if('launch' in b.dataset)composer(agent);
      if('continue' in b.dataset)composer(agent,log[Number(b.dataset.continue)].id);
      if('compose' in b.dataset)composer(selected);
      if('direct' in b.dataset){dialog.close();useDirector(selected.id);}
      if('skill' in b.dataset)composer(agent,'',skills[Number(b.dataset.skill)]);
      if('refresh' in b.dataset){b.disabled=true;const i=Number(b.dataset.refresh);try{log[i]=await api('/api/providers/runs/'+log[i].id);drawRuns();}catch(err){b.textContent=err.message;b.disabled=false;}}
    });
    dialog.addEventListener('close',()=>{detailSeq++;});
    $('[data-pane=skills] form').onsubmit=async e=>{
      e.preventDefault();const f=e.currentTarget,source=f.elements.vendor.value,q=f.elements.skillQuery.value;$('.fh-slist').textContent='正在搜索…';
      try{const result=await api('/api/providers/skills?'+new URLSearchParams({source,q}));skills=result.candidates||result.skills||[];
        $('.fh-slist').innerHTML=skills.map((s,i)=>`<article><b>${esc(s.name || s.title)}</b><p>${esc(s.description)}</p>${source==='libtv' && s.selection?`<button data-skill="${i}">使用此技能</button>`:''}</article>`).join('')||'<p>没有匹配的技能。</p>';}catch(err){$('.fh-slist').textContent=err.message;}
    };
    $('.fh-submit').onsubmit=async e=>{
      e.preventDefault();const f=e.currentTarget,b=f.querySelector('button'),prompt=f.querySelector('textarea').value.trim();if(!prompt)return;
      const params=Object.fromEntries([...f.querySelectorAll('[data-param]')].filter(c=>c.value).map(c=>[c.dataset.param,JSON.parse(c.value)]));
      const signature=JSON.stringify([selected.source,selected.id,selected.kind,parent,prompt,skillChoice?.skillRefId,params]);if(attempt?.signature!==signature)attempt={signature,id:crypto.randomUUID()};
      b.disabled=true;$('.fh-msg').textContent='正在向官方提交…';
      try{await api('/api/providers/runs',{method:'POST',body:{requestId:attempt.id,confirm:true,source:selected.source,model:selected.id || '',kind:selected.kind,parent,prompt,params,skill:skillChoice?.selection}});log=await api('/api/providers/runs');dialog.close();selectTab('runs');}catch(err){$('.fh-msg').textContent=err.message;}finally{b.disabled=false;}
    };
    cards();
  } catch (e) {root.innerHTML=`<h1>共享模型与积分</h1><p role="alert">${esc(e.message)}</p>`;}
}
