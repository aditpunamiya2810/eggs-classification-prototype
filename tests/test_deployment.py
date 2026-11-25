import io,json,sys,unittest,threading,hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from PIL import Image
from fastapi.testclient import TestClient
from eggscope.app import create_app
from eggscope.config import Settings
from eggscope.video import video_packets
PASSWORD='test-password-long-enough'
class Service:
 def status(self):return {'loaded':True}
 def predict(self,*a,**kw):return {'total':0,'counts':{},'detections':[],'capture_mode':kw.get('capture_mode','single')}
def decoder(reported=3):
 captures=[]
 class Capture:
  def __init__(self,path):self.path=path;self.index=0;self.released=False;captures.append(self)
  def isOpened(self):return True
  def get(self,key):return {1:10,2:reported,3:max(0,self.index-1)*100}.get(key,0)
  def read(self):
   if self.index>=3:return False,None
   self.index+=1;return True,np.zeros((100,120,3),dtype=np.uint8)
  def release(self):self.released=True
 return SimpleNamespace(VideoCapture=Capture,CAP_PROP_FPS=1,CAP_PROP_FRAME_COUNT=2,CAP_PROP_POS_MSEC=3,COLOR_BGR2RGB=4,cvtColor=lambda f,c:f),captures
class Tests(unittest.TestCase):
 def client(self,**kw):return TestClient(create_app(Service(),Settings(password=PASSWORD,**kw)))
 def auth(self):return ('reviewer',PASSWORD)
 def image(self):
  f=io.BytesIO();Image.new('RGB',(200,200)).save(f,'PNG');return ('test.png',f.getvalue(),'image/png')
 def test_password_required(self):
  with self.assertRaises(ValueError):create_app(Service(),Settings())
 def test_auth_and_health(self):
  with self.client() as c:
   for p in ['/','/static/app.js','/api/status','/capture-setup']:self.assertEqual(c.get(p).status_code,401)
   for p in ['/healthz','/readyz']:self.assertEqual(c.get(p).status_code,200)
   self.assertEqual(c.get('/',auth=self.auth()).status_code,200)
 def test_no_mutation_routes(self):
  with self.client() as c:
   for p in ['/api/artifacts/import-path','/api/artifacts/upload','/api/model/load']:self.assertEqual(c.post(p,auth=self.auth(),json={}).status_code,404)
   self.assertEqual(c.get('/openapi.json',auth=self.auth()).status_code,404)
 def test_image_headers(self):
  with self.client() as c:
   r=c.post('/api/predict',auth=self.auth(),files={'image':self.image()});self.assertEqual(r.status_code,200,r.text)
   self.assertIn('processed_at_utc',r.json());self.assertEqual(r.headers['cache-control'],'no-store')
   self.assertIn("script-src 'self'",r.headers['content-security-policy'])
 def test_bad_media_mode_origin(self):
  with self.client() as c:
   self.assertEqual(c.post('/api/predict',auth=self.auth(),files={'image':('x.jpg',b'bad')}).status_code,400)
   self.assertEqual(c.post('/api/predict',auth=self.auth(),files={'image':self.image()},data={'capture_mode':'unknown'}).status_code,400)
   self.assertEqual(c.post('/api/predict',auth=self.auth(),files={'image':self.image()},headers={'Origin':'https://evil.invalid'}).status_code,403)
 def test_media_bounds(self):
  for settings,code in [({'max_image_bytes':10},413),({'max_image_pixels':10},400)]:
   with self.client(**settings) as c:self.assertEqual(c.post('/api/predict',auth=self.auth(),files={'image':self.image()}).status_code,code)
 def test_chunked_and_length_bounds(self):
  with self.client(max_body_bytes=10) as c:
   for body in [b'x'*11,iter([b'x'*6,b'y'*6])]:self.assertEqual(c.post('/api/predict',auth=self.auth(),content=body).status_code,413)
 def test_rate_limit(self):
  with self.client(requests_per_minute=1) as c:
   self.assertEqual(c.get('/api/status',auth=self.auth()).status_code,200);self.assertEqual(c.get('/api/status',auth=self.auth()).status_code,429)
 def test_explicit_public_mode(self):
  with TestClient(create_app(Service(),Settings(public_demo=True))) as c:self.assertEqual(c.get('/api/status').status_code,200)
 def test_video_and_cleanup(self):
  module,captures=decoder()
  with patch.dict(sys.modules,cv2=module),self.client() as c:
   r=c.post('/api/video/predict',auth=self.auth(),files={'video':('test.mp4',b'fixture')});self.assertEqual(r.status_code,200)
   packets=[json.loads(x) for x in r.text.splitlines()];frames=[p['frame'] for p in packets if p['type']=='frame']
   self.assertEqual([f['source_frame_number'] for f in frames],[1,2,3]);self.assertEqual([f['video_time_seconds'] for f in frames],[0,.1,.2])
   self.assertTrue(all(f['total']==0 and f['processed_at_utc'] for f in frames));self.assertEqual(packets[-1]['type'],'complete')
   self.assertTrue(captures[0].released);self.assertFalse(Path(captures[0].path).exists())
 def test_video_limit_releases_lock(self):
  module,captures=decoder()
  with patch.dict(sys.modules,cv2=module),self.client(max_video_frames=2) as c:
   r=c.post('/api/video/predict',auth=self.auth(),files={'video':('test.mp4',b'fixture')})
   self.assertEqual(json.loads(r.text.splitlines()[-1])['type'],'error');self.assertFalse(Path(captures[0].path).exists())
   self.assertEqual(c.post('/api/predict',auth=self.auth(),files={'image':self.image()}).status_code,200)
 def test_unknown_frame_limit_cancel(self):
  module,captures=decoder(0)
  with patch.dict(sys.modules,cv2=module):
   g=video_packets('fixture',Service(),.25,'single',True,settings=Settings(max_video_frames=1));next(g);next(g)
   with self.assertRaises(ValueError):next(g)
   self.assertTrue(captures[0].released)
   event=threading.Event();event.set();self.assertEqual(len(list(video_packets('fixture',Service(),.25,'single',True,cancel=event))),1)
 def test_bundle_hashes(self):
  root=Path(__file__).resolve().parents[1]/'models'
  for name,digest in json.loads((root/'sha256.json').read_text()).items():self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),digest,name)

 def test_busy_service_rejects_second_analysis(self):
  started=threading.Event();finish=threading.Event()
  class Slow(Service):
   def predict(self,*a,**kw):
    started.set();finish.wait(5);return super().predict(*a,**kw)
  with TestClient(create_app(Slow(),Settings(password=PASSWORD))) as c:
   responses=[]
   thread=threading.Thread(target=lambda:responses.append(c.post('/api/predict',auth=self.auth(),files={'image':self.image()})))
   thread.start()
   try:
    self.assertTrue(started.wait(2))
    self.assertEqual(c.post('/api/predict',auth=self.auth(),files={'image':self.image()}).status_code,429)
   finally:finish.set();thread.join(5)
   self.assertEqual(responses[0].status_code,200)
 def test_corrupted_bundle_fails_before_loading(self):
  import tempfile
  from eggscope.bundle import load_bundled_model
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'sha256.json').write_text(json.dumps({'best.pt':'wrong'}));(root/'best.pt').write_bytes(b'broken')
   with self.assertRaisesRegex(RuntimeError,'integrity'):load_bundled_model(Service(),root,Settings())
