"""Register Framehouse and authorize the account using the vendor's browser consent page."""
import base64,hashlib,json,os,secrets,threading,time,webbrowser
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from urllib.parse import parse_qs,urlsplit,urlencode
from providerhub import PRIVATE,LIB,MCP,remote,saved,save,store_token

CALLBACK='http://127.0.0.1:48783/callback'
def authorize():
    state=secrets.token_urlsafe(36);verifier=secrets.token_urlsafe(48)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    client=saved('libtv-client')
    if not client:
        client,_=remote(LIB+'/register',dict(client_name='Framehouse Studio',redirect_uris=[CALLBACK],response_types=['code'],grant_types=['authorization_code','refresh_token'],token_endpoint_auth_method='none'))
        if not client.get('client_id'):raise ValueError('注册失败')
        save('libtv-client',client)
    url=LIB+'/authorize?'+urlencode(dict(response_type='code',client_id=client['client_id'],redirect_uri=CALLBACK,state=state,code_challenge=challenge,code_challenge_method='S256',resource=MCP,scope='libtv:account:read libtv:project:read libtv:project:write libtv:media:write libtv:task:write libtv:export:write'))
    class Callback(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_GET(self):
            parts=urlsplit(self.path);q=parse_qs(parts.query)
            if self.headers.get('Host')!='127.0.0.1:48783' or parts.path!='/callback' or not secrets.compare_digest(q.get('state',[''])[0],state):
                self.send_error(404);return
            ok=False
            if q.get('code'):
                try:
                    token,_=remote(LIB+'/token',dict(grant_type='authorization_code',client_id=client['client_id'],code=q['code'][0],redirect_uri=CALLBACK,code_verifier=verifier,resource=MCP),form=True)
                    store_token(token);ok=True
                except Exception:pass
            self.send_response(200 if ok else 400);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.end_headers()
            self.wfile.write(('<title>Framehouse</title><p>'+('LibTV 已连接 Framehouse，可以关闭本页。' if ok else '未完成授权，请重新连接。')+'</p>').encode())
            self.server.finished=True
    with HTTPServer(('127.0.0.1',48783),Callback) as s:
        s.finished=False;s.timeout=2
        # The URL contains a one-use state. Keep it outside app logs and package archives.
        route=PRIVATE/'libtv-authorize-url'
        save('auth-status',{'pending':True});fd=os.open(route,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,'w') as f:f.write(url)
        if not os.getenv('FRAMEHOUSE_HEADLESS_AUTH'):webbrowser.open(url)
        until=time.monotonic()+600
        try:
            while not s.finished and time.monotonic()<until:s.handle_request()
        finally:
            route.unlink(missing_ok=True);save('auth-status',{'pending':False})
if __name__=='__main__':authorize()
