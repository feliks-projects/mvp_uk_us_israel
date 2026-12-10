import io, json, os, tempfile, unittest
from pathlib import Path
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator
from unittest.mock import patch
import app

class WSGITest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.old=app.DB; app.DB=Path(self.tmp.name)/'wsgi.sqlite'; app.init(); app.RATE.clear()
 def tearDown(self): app.DB=self.old; self.tmp.cleanup()
 def request(self,path,body=None,cookie='',headers=None):
  env={}; setup_testing_defaults(env); p,_,q=path.partition('?'); raw=json.dumps(body).encode() if body is not None else b''; env.update(PATH_INFO=p,QUERY_STRING=q,REQUEST_METHOD='POST' if body is not None else 'GET',CONTENT_TYPE='application/json',CONTENT_LENGTH=str(len(raw)),HTTP_COOKIE=cookie); env['wsgi.input']=io.BytesIO(raw); env.update(headers or {}); result={}
  def start(status,headers,exc_info=None): result.update(status=int(status.split()[0]),headers=dict(headers)); return lambda x: None
  iterable=validator(app.app)(env,start)
  try: result['body']=b''.join(iterable)
  finally: iterable.close()
  return result
 def test_wsgi_routes_and_session(self):
  self.assertEqual(self.request('/')['status'],200); self.assertEqual(self.request('/static/app.js')['status'],200); self.assertEqual(self.request('/b/test')['status'],200)
  reg=self.request('/api/auth/register',{'email':'wsgi@example.test','password':'test-password-123','business':'WSGI','professional':'Jane','slug':'wsgi'}); self.assertEqual(reg['status'],200); cookie=reg['headers']['Set-Cookie'].split(';')[0]; self.assertEqual(json.loads(self.request('/api/me',cookie=cookie)['body'])['slug'],'wsgi'); self.assertEqual(self.request('/api/me')['status'],401)
 def test_cron_authorization(self):
  with patch.dict(os.environ,{'CRON_SECRET':'test-secret'}):
   self.assertEqual(self.request('/api/cron')['status'],401); self.assertEqual(self.request('/api/cron',headers={'HTTP_AUTHORIZATION':'Bearer test-secret'})['status'],200)
 def test_cloud_no_database_fails_closed(self):
  with patch.object(app,'CLOUD',True),patch.object(app,'DATABASE_URL',None),patch.object(app,'_initialized',False):
   self.assertEqual(self.request('/')['status'],200); self.assertEqual(self.request('/api/health')['status'],503)
