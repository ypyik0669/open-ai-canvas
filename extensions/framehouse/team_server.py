"""Invitation-only team studio. The tunnel connects solely to this separate data store."""
import argparse
import hashlib
import html
import http.cookies
import json
import os
import re
import secrets
import sqlite3
import time
import canvas_accounts
from urllib.parse import urlencode, urlsplit
from server import Studio,LocalServer,initialize,director_service,connectors
from store import DATA,Problem

HOST='studio.psycioxyxs.my'
COOKIE='__Host-framehouse_team'
TTL=30*86400
LOGIN="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Framehouse · 团队工作室</title><style>*{box-sizing:border-box}body{margin:0;min-height:100vh;background:#141813;color:#eef2e8;display:grid;place-items:center;font:15px/1.55 system-ui,sans-serif}main{width:min(91vw,430px);padding:36px;border:1px solid #3b4335;background:#20251d;border-radius:16px}small{color:#bcdd94;font-weight:650}h1{font-size:28px;margin:20px 0 10px}p{color:#bac3b1}label{display:block}input,button{margin-top:8px;width:100%;padding:12px 14px;border-radius:7px;font:inherit}input{background:#191d17;border:1px solid #626d57;color:white}button{cursor:pointer;color:#192117;background:#d0eea8;border:0;font-weight:700}output{display:block;color:#eabd9e;margin-top:9px}</style><main><small>FRAMEHOUSE STUDIO</small><h1>进入团队工作室</h1><p>使用工作室所有者给你的邀请链接或邀请码登录。</p><form><label>邀请码<input type="password" name="invite" autocomplete="off" required></label><button>进入工作台</button><output role="alert"></output></form></main><script>const f=document.querySelector('form'),v=new URLSearchParams(location.hash.slice(1)).get('invite');if(v){f.invite.value=v;history.replaceState(null,'',location.pathname)}f.onsubmit=async(e)=>{e.preventDefault();f.querySelector('button').disabled=true;try{const r=await fetch('/team/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({invite:f.invite.value})});if(!r.ok)throw Error('邀请码无效或已使用，请联系工作室所有者。');location.replace('/canvas')}catch(e){f.querySelector('output').textContent=e.message;f.querySelector('button').disabled=false}};</script></html>"""


def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def authdb():
    db=sqlite3.connect(DATA/'team-access.sqlite',timeout=10)
    db.executescript('CREATE TABLE IF NOT EXISTS invites (hash TEXT PRIMARY KEY, name TEXT, expires INTEGER); CREATE TABLE IF NOT EXISTS sessions (hash TEXT PRIMARY KEY, name TEXT, expires INTEGER);')
    return db
def issue(name):
    value=secrets.token_urlsafe(32)
    with authdb() as db:db.execute('INSERT INTO invites VALUES (?,?,?)',(digest(value),name,int(time.time())+7*86400))
    return value

class Team(Studio):
    def session_response(self, token, native, remaining):
        data = b'{"ok":true,"code":0,"data":{"ok":true,"authenticated":true},"msg":""}'
        self.send_response(200)
        for name, value in ((COOKIE, token), (canvas_accounts.NATIVE_COOKIE, native)):
            self.send_header('Set-Cookie', f'{name}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={remaining}')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def json(self, value, code=200):
        if getattr(self, 'native_api', False):
            error = code >= 400
            value = {'code': code if error else 0, 'data': None if error else value,
                     'msg': value.get('error', '') if error else ''}
        return super().json(value, code)

    def log_message(self,*args):pass
    def end_headers(self):
        self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY');self.send_header('Cache-Control','private, no-store');super().end_headers()
    def login_page(self):
        raw=LOGIN.encode();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers()
        if self.command!='HEAD':self.wfile.write(raw)
    def route(self):
        path=urlsplit(self.path).path
        self.native_api = path.startswith('/api/studio/') or path in ('/api/auth/studio-invite', '/api/auth/studio-resume')
        if self.headers.get('Host','').lower()!=HOST:raise Problem('工作室地址无效。',403)
        if self.command not in ('HEAD','GET') and self.headers.get('Origin')!='https://'+HOST:
            raise Problem('请从工作室页面操作。',403)
        if '%' in path or '..' in path or '//' in path or '\\' in path:raise Problem('无效路径。',400)
        if path in ('/team/login','/api/auth/studio-invite') and self.command=='POST':
            v=self.payload().get('invite','');v=v if isinstance(v,str) and len(v)<=128 else ''
            token=secrets.token_urlsafe(40)
            with authdb() as db:
                db.execute('BEGIN IMMEDIATE')
                r=db.execute('SELECT name FROM invites WHERE hash=? AND expires>?',(digest(v),time.time())).fetchone()
                if not r:raise Problem('邀请码无效或已使用。',403)
                native=canvas_accounts.member_login(r[0])
                db.execute('DELETE FROM invites WHERE hash=?',(digest(v),));db.execute('INSERT INTO sessions VALUES (?,?,?)',(digest(token),r[0],int(time.time())+TTL))
            return self.session_response(token, native, TTL)
        jar=http.cookies.SimpleCookie()
        try:jar.load(self.headers.get('Cookie',''))
        except http.cookies.CookieError:pass
        cookie=jar.get(COOKIE); key=digest(cookie.value) if cookie else ''
        with authdb() as db:member=db.execute('SELECT name, expires FROM sessions WHERE hash=? AND expires>?',(key,time.time())).fetchone()
        if path == '/api/auth/studio-resume' and self.command == 'POST':
            if not member:
                return self.json({'authenticated': False})
            native = jar.get(canvas_accounts.NATIVE_COOKIE)
            restored = canvas_accounts.resume_member(member[0], native.value if native else '')
            return self.session_response(cookie.value, restored, max(0, member[1] - int(time.time())))
        if not member:
            if path=='/team/verify' and 'text/html' in self.headers.get('Accept',''):
                target = self.headers.get('X-Forwarded-Uri', '/canvas')
                if target.startswith('/api/') or target == '/api':
                    raise Problem('请使用工作室邀请登录。',401)
                next_path = (target if len(target) <= 4096 and target.startswith('/')
                             and not target.startswith('//') and '\\' not in target else '/canvas')
                self.send_response(303)
                self.send_header('Location', '/join?' + urlencode({'next': next_path}))
                self.end_headers()
                return
            if path in ('/','/join','/login') and self.command in ('GET','HEAD'):return self.login_page()
            raise Problem('请使用工作室邀请登录。',401)
        if path=='/team/verify' and self.command=='GET':return self.json({'ok':True})
        if path in ('/team/logout','/api/auth/logout') and self.command=='POST':
            native=jar.get(canvas_accounts.NATIVE_COOKIE)
            if native:canvas_accounts.call('/auth/logout',{},canvas_accounts.NATIVE_COOKIE+'='+native.value)
            with authdb() as db:db.execute('DELETE FROM sessions WHERE hash=?',(key,))
            self.send_response(200)
            for name in (COOKIE,canvas_accounts.NATIVE_COOKIE):self.send_header('Set-Cookie',name+'=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')
            self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{"ok":true,"code":0,"data":{},"msg":""}');return
        if self.native_api:
            resource = path.removeprefix('/api/studio/')
            readable = r'(?:director(?:/[\w-]+(?:/download)?)?|jobs/[\w-]+|recipes|providers(?:/(?:model|controls|skills|runs(?:/[\w-]+)?))?)'
            writable = r'(?:director(?:/[\w-]+/(?:chat|recipe|produce|canvas))?|providers/runs|recipes(?:/[\w-]+/favorite)?)'
            if not ((self.command == 'GET' and re.fullmatch(readable, resource))
                    or (self.command == 'POST' and re.fullmatch(writable, resource))):
                raise Problem('未找到这个工作室操作。',404)
            native = jar.get(canvas_accounts.NATIVE_COOKIE)
            if not native:raise Problem('画布会话已过期，请重新登录。',401)
            session,_ = canvas_accounts.call('/auth/session',cookie=canvas_accounts.NATIVE_COOKIE+'='+native.value)
            user = session.get('user') or {}
            expected = self.headers.get('X-Canvas-Expected-User')
            if user.get('username') != 'fh-'+digest(member[0])[:20] or (expected and user.get('id') != expected):
                raise Problem('工作室与画布账户不一致，请重新登录。',403)
            self.path = self.path.replace('/api/studio/', '/api/', 1)
        if path=='/api/settings' or path.startswith(('/api/shutdown','/api/local-model','/api/owner')):raise Problem('仅工作台所有者可管理连接。',403)
        if path in ('/login','/join'):self.send_response(303);self.send_header('Location','/');self.end_headers();return
        # Superclass expects its loopback host. Do this only after origin, host and membership checks.
        self.team_member=member[0]
        del self.headers['Host'];self.headers['Host']=f'127.0.0.1:{self.server.server_port}'
        if self.headers.get('Origin'):
            del self.headers['Origin'];self.headers['Origin']='http://'+self.headers['Host']
        return super().route()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--invite');parser.add_argument('--revoke');args=parser.parse_args()
    DATA.mkdir(parents=True,exist_ok=True,mode=0o700)
    if args.invite:
        print('https://'+HOST+'/join#invite='+issue(args.invite));return
    if args.revoke:
        with authdb() as db:
            for table in ('sessions','invites'):db.execute('DELETE FROM '+table+' WHERE name=?',(args.revoke,))
        return
    initialize();director_service.initialize();connectors.apply(connectors.read_saved())
    with LocalServer(('127.0.0.1',48781),Team) as s:s.serve_forever()
if __name__=='__main__':main()
