"""Provision named, non-administrative canvas members from a local studio invitation."""
import hashlib
import json
import secrets
import time
from http.cookies import SimpleCookie
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from providerhub import saved,save
from store import Problem

BASE='http://127.0.0.1:48786/api'
NATIVE_COOKIE='open_ai_canvas_session'

def call(path,body=None,cookie='',method=None):
    headers={'Content-Type':'application/json','X-Forwarded-Proto':'https'}
    if cookie:headers['Cookie']=cookie
    req=Request(BASE+path,headers=headers,data=json.dumps(body).encode() if body is not None else None,method=method)
    try:
        with urlopen(req,timeout=25) as res:
            jar=SimpleCookie();jar.load(res.headers.get('Set-Cookie',''))
            data=json.load(res)
            return data.get('data',data),jar[NATIVE_COOKIE].value if NATIVE_COOKIE in jar else ''
    except HTTPError as e:
        if path == '/auth/login' and e.code in (401,403):
            raise Problem('画布账户无法登录，请联系工作室所有者。',e.code) from None
        try:code=json.load(e).get('error',{});code=code.get('code','') if isinstance(code,dict) else ''
        except (ValueError,AttributeError):code=''
        raise Problem(f'画布服务未受理操作（{e.code} {code}）。',502) from None

def login(creds):
    result,token=call('/auth/login',creds)
    if not token:raise Problem('画布登录未完成。',502)
    return token

def resume_member(name, token):
    suffix = hashlib.sha256(name.encode()).hexdigest()[:20]
    username = 'fh-' + suffix
    if token:
        session, _ = call('/auth/session', cookie=NATIVE_COOKIE + '=' + token)
        user = session.get('user')
        if user:
            if user.get('username') != username or user.get('role') != 'user':
                raise Problem('工作室与画布账户不一致，请使用自己的邀请链接。',403)
            return token
    creds = saved('canvas-member-' + suffix)
    if creds.get('username') != username or not creds.get('password'):
        raise Problem('找不到已绑定的画布账户，请联系工作室所有者。',403)
    return login(creds)

def admin_cookie():
    cached=saved('canvas-owner-session')
    if cached.get('expires',0)>time.time():
        session=NATIVE_COOKIE+'='+cached['token']
        info,_=call('/auth/session',cookie=session)
        if (info.get('user') or {}).get('role')=='admin':return session
    creds=saved('canvas-owner')
    if not creds:
        settings,_=call('/auth/settings')
        if not settings.get('firstUser'):raise Problem('需要本机画布管理员授权。',409)
        creds={'username':'fh-studio-owner','password':secrets.token_urlsafe(40)}
        save('canvas-owner',creds)
        result,token=call('/auth/register',{**creds,'displayName':'Framehouse 管理员','acceptedTerms':True})
        if not token or result['user']['role']!='admin':raise Problem('画布管理员创建未完成。',409)
    else:token=login(creds)
    save('canvas-owner-session',{'token':token,'expires':time.time()+3600})
    return NATIVE_COOKIE+'='+token

def member_login(name):
    suffix=hashlib.sha256(name.encode()).hexdigest()[:20]
    key='canvas-member-'+suffix
    creds=saved(key)
    if not creds:
        creds={'username':'fh-'+suffix,'password':secrets.token_urlsafe(36)}
        call('/admin/users',{**creds,'displayName':name,'role':'user','status':'active'},admin_cookie())
        save(key,creds)
    token=login(creds)
    seed_member_skills(name,token)
    return token

def seed_member_skills(name,token):
    marker='canvas-skills-member-'+hashlib.sha256(name.encode()).hexdigest()[:20]
    if saved(marker):return
    available=saved('canvas-studio-skills')
    if not available:return
    for ident in available.values():
        call('/skills/'+ident+'/add',{},NATIVE_COOKIE+'='+token)
        call('/skills/'+ident+'/agent-mode',{'mode':'auto'},NATIVE_COOKIE+'='+token,'PATCH')
    save(marker,{'initialized':True})

def publish_session(session,cookie):
    """Create a versioned, editable canvas. A repeated export preserves native edits."""
    from direction_state import summary
    if not cookie:raise Problem('请从团队工作室登录后打开无限画布。',401)
    account=NATIVE_COOKIE+'='+cookie
    current,_=call('/auth/session',cookie=account)
    user=current.get('user') or {}
    if not user.get('id'):raise Problem('画布会话已过期，请重新登录。',401)
    entries=[('原始制作简报',session['brief']),('当前要求与技能',summary(session['plan']))]
    changes=[m['text'] for m in session['messages'][1:] if m['role']=='user']
    if changes:entries.append(('后续修改','\n\n'.join(changes)))
    packet=session.get('production') or session.get('packet') or {}
    if isinstance(packet,dict):
        shots=packet.get('shots',[])
        for i,s in enumerate(shots):
            if isinstance(s,dict):entries.append(('镜头 '+str(i+1),json.dumps(s,ensure_ascii=False,indent=2)))
    stamp=hashlib.sha256(json.dumps([user['id'],session['id'],entries],ensure_ascii=False).encode()).hexdigest()[:24]
    ident='fh-'+stamp
    ops=[{'type':'create_canvas','id':ident,'patch':{'title':session['title']+' · 导演工作单'}}]
    for i,(label,body) in enumerate(entries):
        node={'id':'brief-'+str(i),'type':'text','title':label,'position':{'x':100+440*(i%3),'y':100+320*(i//3)},'width':390,'height':260,'metadata':{'content':body}}
        ops.append({'type':'create_node','node':node})
    call('/canvas-projects/'+ident+'/operations',{'mutationId':ident,'baseRevision':0,'operations':ops},account,'PATCH')
    return {'url':'/canvas/'+ident}
