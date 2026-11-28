"""First-party account adapters. Only explicit creation calls can submit work."""
import contextlib
import fcntl
import json
from http.client import IncompleteRead
import os
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from connectors import NoRedirect
from store import Problem

PRIVATE = Path(os.environ.get('FRAMEHOUSE_PROVIDER_DIR', Path.home()/'Library/Application Support/FramehouseStudio/providers'))
LIB = 'https://mcp.liblib.tv'
RELAY = 'https://k.token6688.com'
MCP = LIB+'/mcp'
cache_lock=threading.RLock()
cache={}


def saved(name):
    path=PRIVATE/(name+'.json')
    return json.loads(path.read_text()) if path.exists() else {}


def save(name,value):
    PRIVATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=PRIVATE,delete=False) as f:
        json.dump(value,f,ensure_ascii=False)
    os.replace(f.name,PRIVATE/(name+'.json'))


def remote(url,payload=None,headers=None,form=False,wait=45):
    h=dict(headers or {})
    if payload is not None:
        h['Content-Type']='application/x-www-form-urlencoded' if form else 'application/json'
        payload=(urlencode(payload) if form else json.dumps(payload,ensure_ascii=False)).encode()
    try:
        with build_opener(NoRedirect()).open(Request(url,data=payload,headers=h),timeout=wait) as response:
            meta=response.headers
            if "text/event-stream" in meta.get("Content-Type",""):
                total=0; lines=[]
                while total<8_000_000:
                    raw=response.readline(1_000_000);total+=len(raw)
                    if raw.startswith(b"data:"):lines.append(raw[5:].strip())
                    elif (not raw.strip()) and lines:
                        val=json.loads(b"\n".join(lines));lines=[]
                        if isinstance(val,dict) and ("result" in val or "error" in val):return val,meta
                    if not raw:break
                raise Problem("官方事件流不含完整结果。",502)
            try: body=response.read(8_000_001)
            except IncompleteRead as ex:body=ex.partial
    except HTTPError as ex:
        raise Problem('官方接口返回 HTTP '+str(ex.code)+'。',502) from None
    except (URLError,TimeoutError,OSError):
        raise Problem('暂时无法连接官方服务。',502) from None
    if len(body)>8_000_000: raise Problem('官方响应过大。',502)
    if not body:return {},meta
    if 'text/event-stream' in meta.get('Content-Type',''):
        for block in body.decode().replace('\r\n','\n').split('\n\n'):
            text='\n'.join(l[5:].lstrip() for l in block.splitlines() if l.startswith('data:'))
            if text and text!='[DONE]':
                result=json.loads(text)
                if 'result' in result or 'error' in result:return result,meta
        raise Problem('官方服务未返回结果。',502)
    return json.loads(body),meta


def store_token(token):
    if not token.get('access_token'):raise Problem('LibTV 授权未完成。',502)
    token['expires_at']=time.time()+int(token.get('expires_in',3600))
    save('libtv-token',token)


def lib_token():
    PRIVATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (PRIVATE/'refresh.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        token=saved('libtv-token')
        if token.get('expires_at',0)>time.time()+45:return token['access_token']
        if not token.get('refresh_token'):raise Problem('请在本机连接 LibTV 账户。',409)
        new,_=remote(LIB+'/token',dict(grant_type='refresh_token',refresh_token=token['refresh_token'],client_id=saved('libtv-client')['client_id'],resource=MCP),form=True)
        new.setdefault('refresh_token',token['refresh_token']);store_token(new);return new['access_token']


def rpc(method,params,session=None):
    hdr={'Authorization':'Bearer '+lib_token(),'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-03-26'}
    if session:hdr['Mcp-Session-Id']=session
    data={'jsonrpc':'2.0','method':method,'params':params}
    if not method.startswith('notifications/'):data['id']=str(uuid.uuid4())
    res,headers=remote(MCP,data,hdr)
    if 'error' in res:raise Problem('LibTV 未受理这项操作。'+str(res['error'].get('message',''))[:160],502)
    return res.get('result',{}),headers.get('Mcp-Session-Id',session)


def lib_call(method,params):
    _,sid=rpc('initialize',{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'Framehouse Studio','version':'1.0'}})
    rpc('notifications/initialized',{},sid)
    result,_=rpc(method,params,sid)
    return result


def tool(name,args):
    res=lib_call('tools/call',{'name':name,'arguments':args})
    if res.get('isError'):raise Problem('LibTV 返回：'+str((res.get('content') or [{}])[0].get('text','工具调用未完成。'))[:200],502)
    if res.get('structuredContent'):return res['structuredContent']
    blocks=[x.get('text','') for x in res.get('content',[]) if x.get('type')=='text']
    if len(blocks)==1:
        try:return json.loads(blocks[0])
        except ValueError:return blocks[0]
    return blocks


def relay_cli(*args,stdin=None):
    executable=PRIVATE/'bin/tokengo'
    if not executable.exists():raise Problem('名创 Al 官方 CLI 尚未安装。',409)
    site=[] if '--agent' in args else ['--site',RELAY]
    p=subprocess.run([str(executable),*args,*site],input=stdin,capture_output=True,text=True,timeout=80)
    if p.returncode:
        try:code=json.loads(p.stdout or p.stderr)['error']['code']
        except (ValueError,KeyError,TypeError):code='unavailable'
        raise Problem('名创 Al 未完成请求（'+str(code)[:80]+'）。',502)
    return json.loads(p.stdout)

def catalog(source):
    """Use documented discovery calls. An outage leaves the last successful snapshot visible."""
    def read():
        if source=='libtv':
            rows=tool('search_models',{'action':'search'})['matches']
            return [dict(id=m['modelKey'],name=m.get('displayName') or m['modelKey'],kind=m.get('supportModality') or 'other',description=m.get('description',''),ready=True) for m in rows]
        result=relay_cli('model','list','--agent','opencode')
        allowed=set(saved('relay-allowed') or [])
        return [dict(id=m['id'],name=m.get('display_name') or m['id'],kind=m['category'],description=m.get('description',''),ready=bool(m.get('available')) and (m['category']!='chat' or m['id'] in allowed)) for m in result['models']]
    return snapshot(source+'-catalog',read,3600)

def snapshot(name,loader,ttl):
    with cache_lock:
        guard=cache.setdefault(name,threading.Lock())
    with guard:
        entry=saved(name)
        if entry and time.time()-entry['at']<ttl:return dict(entry,stale=False)
        try:
            entry={'value':loader(),'at':time.time()};save(name,entry)
            return dict(entry,stale=False)
        except (Problem,KeyError,TimeoutError,subprocess.SubprocessError,OSError,ValueError):
            return dict(entry,stale=True) if entry else {'value':None,'at':None,'stale':True}

def bound_owner():
    identity=tool('doctor',{})['identity'];obs=saved('libtv-balance-observation')
    if not obs or obs['ownerUuid']!=identity.get('userUuid') or identity.get('activeTeamId'):
        raise Problem('LibTV 当前身份与已绑定个人账户不一致。',409)
    return {k:obs[k] for k in ('balance','subscription','free','observedAt','suffix')}

def relay_account():
    result=relay_cli('account','balance','--agent','opencode')
    result=result.get('data',result)
    return {'balance':result['available_balance'],'unit':result['unit']}

def overview():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks={k:pool.submit(f) for k,f in {'libtv':lambda:snapshot('libtv-wallet',bound_owner,180),'relay':lambda:snapshot('relay-wallet',relay_account,45),'libModels':lambda:catalog('libtv'),'relayModels':lambda:catalog('relay')}.items()}
        return {k:v.result() for k,v in tasks.items()}

def choose(source,ident):
    if source not in ('libtv','relay') or not isinstance(ident,str):raise Problem('请选择服务与模型。')
    result=catalog(source)
    match=next((m for m in result['value'] or [] if m['id']==ident),None)
    if not match:raise Problem('模型未在当前目录中找到。',404)
    return match

def relay_director(ident):
    model=choose('relay',ident)
    if not model['ready'] or model['kind']!='chat':raise Problem('此模型未开放导演文字对话。',409)
    cfg=saved('relay-provider')
    if not cfg.get('key') or cfg.get('base','').rstrip('/')!=RELAY+'/v1':raise Problem('名创 Al 的服务端连接需要重新核对。',409)
    return cfg['base'].rstrip('/'),ident,cfg['key']

def model_detail(source,ident):
    model=choose(source,ident)
    if source=='libtv':
        result=tool('get_model',{'model':ident})
        return result.get('inputContract',result)
    if model['kind']=='chat':return {k:v for k,v in model.items() if k!='ready'}
    result=relay_cli('model','get','--agent','opencode','--type',model['kind'],'--model',ident)
    return result.get('model',result).get('param_schema',{})

def public_skills(source,query):
    import hashlib
    query=query.strip()[:100]
    if source=='libtv':load=lambda:tool('search_skill_templates',{'query':query,'page':1,'pageSize':20})
    elif source=='relay':load=lambda:relay_cli('skill','list','--agent','opencode','--q',query,'--page','1','--size','20')
    else:raise Problem('未知技能库。',404)
    entry=snapshot(source+'-skills-'+hashlib.sha256(query.encode()).hexdigest(),load,600)
    if entry['value'] is None:raise Problem('技能服务暂时无法访问，请稍后重新搜索。',502)
    return {**entry['value'],'stale':entry['stale']}

def enum_controls(source,ident):
    detail=model_detail(source,ident)
    fields=(detail.get('parameterSchemas',{}).get('generate',{}).get('properties',{}) if source=='libtv' else detail)
    if not isinstance(fields,dict):return {}
    controls={}
    for key,item in fields.items():
        if not isinstance(item,dict):continue
        choices=item.get('enum')
        if not isinstance(choices,list) or not choices or len(choices)>120:continue
        # The relay CLI can import local paths from file parameters. Only publish scalar choices from its own schema.
        values=[x for x in choices if type(x) in (bool,int,float,str) and (not isinstance(x,str) or (len(x)<=90 and not any(c in x for c in ('/','\\','\x00'))))]
        if values:
            label=item.get('label') or key
            controls[key]={'label':label.get('zh',key) if isinstance(label,dict) else str(label),'choices':values,'default':item.get('default')}
    return controls
