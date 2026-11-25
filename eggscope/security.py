"""Authenticate before parsing uploads and bound request size before multipart handling."""
import asyncio
import base64
from collections import OrderedDict, deque
import secrets
import tempfile
import time
from urllib.parse import urlsplit
from starlette.responses import JSONResponse


HEADERS={
    'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
    'Cache-Control':'no-store',
    'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self' https://huggingface.co",
    'Permissions-Policy':'camera=(self), microphone=(), geolocation=()',
}


class SecurityMiddleware:
    def __init__(self,app,settings):
        self.app=app;self.settings=settings;self.slots=asyncio.Semaphore(2)
        self.requests=OrderedDict();self.auth_failures=OrderedDict()

    def limited(self,table,key,limit):
        now=time.monotonic();items=table.pop(key,deque())
        while items and items[0]<now-60:items.popleft()
        result=len(items)>=limit
        if not result:items.append(now)
        table[key]=items
        while len(table)>2048:table.popitem(last=False)
        return result

    def authorized(self,headers):
        if self.settings.public_demo:return True
        try:
            kind,token=headers.get('authorization','').split(' ',1)
            if kind.lower()!='basic':return False
            user,separator,password=base64.b64decode(token,validate=True).partition(b':')
            return bool(separator) and secrets.compare_digest(user,self.settings.username.encode()) and secrets.compare_digest(password,self.settings.password.encode())
        except (ValueError,UnicodeError):return False

    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await self.app(scope,receive,send)
        headers={k.decode('latin1').lower():v.decode('latin1') for k,v in scope['headers']}
        async def secure_send(message):
            if message['type']=='http.response.start':
                existing=[(k,v) for k,v in message.get('headers',[]) if k.lower() not in {n.lower().encode() for n in HEADERS}]
                message['headers']=existing+[(k.encode(),v.encode()) for k,v in HEADERS.items()]
            await send(message)
        async def reject(code,message,extra=None):
            await JSONResponse({'detail':message},status_code=code,headers=extra)(scope,receive,secure_send)
        if scope['path'] in {'/healthz','/readyz'}:
            return await self.app(scope,receive,secure_send)
        key=(scope.get('client') or ('unknown',0))[0]
        if not self.authorized(headers):
            if self.limited(self.auth_failures,key,30):return await reject(429,'Too many sign-in attempts. Retry in a minute.',{'Retry-After':'60'})
            return await reject(401,'Reviewer sign-in required.',{'WWW-Authenticate':'Basic realm="EggScope reviewer demo", charset="UTF-8"'})
        if scope['path'].startswith('/api/') and self.limited(self.requests,key,self.settings.requests_per_minute):
            return await reject(429,'Request limit reached. Retry in a minute.',{'Retry-After':'60'})
        if scope['method'] not in {'GET','HEAD','OPTIONS'}:
            origin=headers.get('origin')
            if origin:
                parsed=urlsplit(origin)
                if parsed.netloc!=headers.get('host') and origin.rstrip('/') not in self.settings.allowed_origins:
                    return await reject(403,'Open the app from its own website address.')
        if scope['method']!='POST':return await self.app(scope,receive,secure_send)
        try:length=int(headers.get('content-length','0'))
        except ValueError:return await reject(400,'Invalid Content-Length.')
        if length<0 or length>self.settings.max_body_bytes:return await reject(413,'Upload exceeds the configured request limit.')
        if self.slots.locked():return await reject(429,'The demo is busy. Retry shortly.',{'Retry-After':'5'})
        await self.slots.acquire()
        try:
            # Bounded disk spool handles chunked requests as well as Content-Length.
            with tempfile.SpooledTemporaryFile(max_size=1024**2) as body:
                total=0
                while True:
                    message=await receive()
                    if message['type']=='http.disconnect':return
                    if message['type']!='http.request':continue
                    chunk=message.get('body',b'');total+=len(chunk)
                    if total>self.settings.max_body_bytes:return await reject(413,'Upload exceeds the configured request limit.')
                    body.write(chunk)
                    if not message.get('more_body',False):break
                body.seek(0);replayed=False
                async def bounded_receive():
                    nonlocal replayed
                    if not replayed:
                        chunk=body.read(65536)
                        if chunk:
                            replayed=body.tell()>=total
                            return {'type':'http.request','body':chunk,'more_body':not replayed}
                        replayed=True
                        return {'type':'http.request','body':b'','more_body':False}
                    return await receive()
                await self.app(scope,bounded_receive,secure_send)
        finally:self.slots.release()
