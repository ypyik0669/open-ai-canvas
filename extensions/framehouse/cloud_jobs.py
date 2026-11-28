"""Workspace-owned remote tasks. Persist request fingerprints before invoking a provider."""
import hashlib
import json
import sqlite3
import time
import uuid
from urllib.parse import urlsplit
import providerhub as hub
from store import DATA,Problem

def db():
    conn=sqlite3.connect(DATA/'provider-jobs.sqlite',timeout=15)
    conn.row_factory=sqlite3.Row
    conn.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, owner TEXT, fingerprint TEXT, source TEXT, kind TEXT, model TEXT, state TEXT, project TEXT, remote TEXT, reply TEXT, created REAL)')
    if 'outputs' not in {r[1] for r in conn.execute('PRAGMA table_info(runs)')}:
        try:conn.execute("ALTER TABLE runs ADD COLUMN outputs TEXT NOT NULL DEFAULT '[]'")
        except sqlite3.OperationalError:
            if 'outputs' not in {r[1] for r in conn.execute('PRAGMA table_info(runs)')}:raise
    return conn

def view(row):
    return {**{k:row[k] for k in ('id','source','kind','model','state','reply','created')},'outputs':json.loads(row['outputs'])}

def history(owner):
    with db() as c:return [view(r) for r in c.execute('SELECT * FROM runs WHERE owner=? ORDER BY created DESC LIMIT 100',(owner,))]

def get(c,uid,owner):
    row=c.execute('SELECT * FROM runs WHERE id=? AND owner=?',(uid,owner)).fetchone()
    if not row:raise Problem('未找到此工作室操作。',404)
    return row

def receipt(result):
    if not isinstance(result,dict):return ''
    v=result.get('presentation') or result.get('outcome') or {}
    if isinstance(v,str):return v[:18000]
    if isinstance(v,dict):
        for key in ('text','message','summary','markdown','answer','content'):
            if isinstance(v.get(key),str):return v[key][:18000]
    return ''

def media_links(info):
    found=[]
    def visit(value,depth=0):
        if depth>7:return
        if isinstance(value,list):
            for item in value[:50]:visit(item,depth+1)
        if isinstance(value,dict):
            for key,v in value.items():
                if key in ('mediaUrl','videoUrl','audioUrl','imageUrl','downloadUrl','output_url','result_url','file_url','media_url','video_url','audio_url','image_url','final_url','url') and isinstance(v,str):
                    u=urlsplit(v)
                    if u.scheme=='https' and u.hostname and not u.username and v not in found:found.append(v)
                elif key not in ('inputs','input','request','prompt'):visit(v,depth+1)
    visit(info)
    return found[:30]

def first(data,*keys):
    if not isinstance(data,dict):return ''
    return next((str(data[k]) for k in keys if isinstance(data.get(k),(int,str)) and data[k]),'')

def submit(owner,body):
    if body.get('confirm') is not True:raise Problem('请先确认使用共享账户积分。')
    try:uid=str(uuid.UUID(str(body.get('requestId',''))))
    except ValueError:raise Problem('缺少有效的提交编号。')
    source=body.get('source'); model=body.get('model','');kind=body.get('kind');msg=body.get('prompt')
    parent=body.get('parent','')
    if not isinstance(msg,str) or not 1<=len(msg.strip())<=60000:raise Problem('请输入 1–60000 字需求。')
    if kind=='agent' and source=='libtv':
        model=''
    else:
        m=hub.choose(source,model)
        if not m['ready'] or kind not in ('image','audio','video') or m['kind']!=kind:raise Problem('此模型未开放该生成方式。',409)
    skill=body.get('skill')
    if skill is not None:
        if kind!='agent' or not isinstance(skill,dict):raise Problem('技能选择无效。')
        fields=('templateUuid','skillRefId','name','version','skillUuid','snapshotId')
        skill={k:skill[k] for k in fields if isinstance(skill.get(k),str) and len(skill[k])<=256}
        if not skill.get('templateUuid') or not skill.get('skillRefId'):raise Problem('请选择官方技能搜索结果。')
    params=body.get('params',{})
    if not isinstance(params,dict) or len(params)>30:raise Problem('模型选项无效。')
    if params:
        if kind=='agent':raise Problem('文字 Agent 不接受生成参数。')
        controls=hub.enum_controls(source,model)
        if any(k not in controls or not any(type(v)==type(x) and v==x for x in controls[k]['choices']) for k,v in params.items()):
            raise Problem('模型选项已变化，请重新选择。')
    fp=hashlib.sha256(json.dumps([source,model,kind,msg,parent,skill,params],ensure_ascii=False).encode()).hexdigest()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT * FROM runs WHERE id=?',(uid,)).fetchone()
        if r:
            if r['owner']!=owner or r['fingerprint']!=fp:raise Problem('提交编号与原始请求不一致。',409)
            if r['state']!='待核对' and not (r['state']=='提交中' and time.time()-r['created']>180):return view(r)
            if time.time()-r['created']>86400:raise Problem('原提交超过可安全重试时间，请到官方任务记录核对。',409)
            c.execute("UPDATE runs SET state='提交中' WHERE id=?",(uid,))
        else:c.execute('INSERT INTO runs (id,owner,fingerprint,source,kind,model,state,project,remote,reply,created) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(uid,owner,fp,source,kind,model,'提交中','','','',time.time()))
    try:
        remote=''; project=''; info={};prior=''
        if source=='libtv':
            hub.bound_owner()
            if parent:
                with db() as c:p=get(c,parent,owner)
                if p['source']!='libtv' or kind!='agent' or p['kind']!='agent' or not p['remote']:raise Problem('请先选择这个会话的上一轮。')
                project=p['project'];prior=p['remote']
            else:
                created=hub.tool('create_project',dict(name='Framehouse · '+uid[:8],idempotencyKey=uid+'-project',openInBrowser=False))
                project=first(created,'projectId','project_id','id') or first(created.get('project',{}),'id','projectId','project_id') or first(created.get('projectContext',{}),'projectId','project_id','id')
            if not project:raise Problem('服务尚未返回已创建的项目编号。',502)
            if kind=='agent':
                args=dict(projectId=project,idempotencyKey=uid,message=msg,autoGenerate=False)
                if prior:args['runId']=prior
                if skill:args['skills']=[skill]
                info=hub.tool('run_agent',args);remote=first(info,'runId')
            else:
                info=hub.tool('generation_submit',dict(project_id=project,idempotency_key=uid,kind=kind,request=dict(model=model,prompt=msg,params=params)));remote=first(info,'task_id','taskId')
        else:
            result=hub.relay_cli('generation','create','--agent','opencode','--request',uid,'--input','-',stdin=json.dumps(dict(model_id=model,modality=kind,params={**params,'prompt':msg}),ensure_ascii=False))
            info=result.get('data',result);remote=first(info,'generation_id','id','task_id') or first(info.get('generation',{}),'id','generation_id')
        if not remote:raise Problem('上游尚未返回任务编号，请用原提交编号核对。',502)
        with db() as c:
            c.execute('UPDATE runs SET state=?,project=?,remote=?,reply=?,outputs=? WHERE id=?',(first(info,'status','state') or '已提交',project,remote,receipt(info),json.dumps(media_links(info)) if kind!='agent' else '[]',uid))
            return view(get(c,uid,owner))
    except Exception:
        with db() as c:c.execute("UPDATE runs SET state='待核对' WHERE id=?",(uid,))
        raise

def refresh(owner,uid):
    with db() as c:r=get(c,uid,owner)
    if not r['remote']:return view(r)
    if r['source']=='relay':
        result=hub.relay_cli('generation','get','--agent','opencode','--generation',r['remote'])
        info=result.get('data',result);info=info.get('generation',info)
    elif r['kind']=='agent':info=hub.tool('get_agent_status',dict(projectId=r['project'],runId=r['remote']))
    else:info=hub.tool('task_status',dict(project_id=r['project'],task_id=r['remote']))
    with db() as c:
        c.execute('UPDATE runs SET state=?,reply=?,outputs=? WHERE id=?',(first(info,'remoteRunStatus','status','state') or r['state'],receipt(info) or r['reply'],json.dumps(media_links(info)) if r['kind']!='agent' and media_links(info) else r['outputs'],uid))
        return view(get(c,uid,owner))
