"""Regression checks: API snapshots, query count, pooling and PG statement construction."""
import io, json, os, sys, tempfile, time, unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
import app, postgres_db

class SnapshotTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=app.DB;app.DB=Path(self.tmp.name)/'test.sqlite';app.init();app.RATE.clear()
 def tearDown(self): app.DB=self.old;self.tmp.cleanup()
 def req(self,path,body=None,cookie=''):
  env={};setup_testing_defaults(env);p,_,q=path.partition('?');raw=json.dumps(body).encode() if body is not None else b'';env.update(PATH_INFO=p,QUERY_STRING=q,REQUEST_METHOD='POST' if body is not None else 'GET',CONTENT_TYPE='application/json',CONTENT_LENGTH=str(len(raw)),HTTP_COOKIE=cookie);env['wsgi.input']=io.BytesIO(raw);result={}
  def start(status,headers):result.update(status=int(status.split()[0]),headers=dict(headers))
  result['body']=json.loads(b''.join(app.app(env,start)));return result
 def register(self,slug):
  r=self.req('/api/auth/register',{'email':slug+'@example.test','password':'test-password-123','business':slug,'professional':'Jane','slug':slug});self.assertEqual(r['status'],200);return r['headers']['Set-Cookie'].split(';')[0]
 def test_snapshot_matches_lists_and_isolates_accounts(self):
  a=self.register('studio-a');b=self.register('studio-b')
  self.assertEqual(self.req('/api/services',{'name':'Cut','price':40,'duration':30},a)['status'],200)
  r=self.req('/api/dashboard',cookie=a);self.assertEqual(r['status'],200);d=r['body'];self.assertNotIn('password',d['profile']);self.assertEqual(d['profile']['slug'],'studio-a');self.assertEqual(len(d['services']),1)
  for key in app.DASHBOARD_QUERIES:self.assertEqual(d[key],self.req('/api/'+key,cookie=a)['body'])
  self.assertEqual(self.req('/api/dashboard',cookie=b)['body']['services'],[]);self.assertEqual(self.req('/api/dashboard')['status'],401)
  self.assertEqual(r['headers']['Cache-Control'],'no-store');self.assertIn('db_acquire;dur=',r['headers']['Server-Timing']);self.assertIn('db_work;dur=',r['headers']['Server-Timing'])
  self.assertEqual(self.req('/api/health')['body']['version'],'0.3.0')
 def test_availability_uses_one_overlap_query(self):
  cookie=self.register('studio-slots');p=self.req('/api/me',cookie=cookie)['body'];p['hours']={str(i):[['09:00','17:00']] for i in range(7)};self.req('/api/profile',p,cookie);self.req('/api/services',{'name':'Cut','price':40,'duration':30},cookie);s=self.req('/api/services',cookie=cookie)['body'][0]
  d=(datetime.now(timezone.utc)+timedelta(days=2)).date().isoformat()
  with app.tx() as c:
   class Count:
    n=0
    def execute(self,*args):self.n+=1;return c.execute(*args)
   conn=Count();slots=app.slots(conn,p,s,d);self.assertGreater(len(slots),20);self.assertEqual(conn.n,1)
 def test_expired_deposit_still_expires_on_read(self):
  cookie=self.register('studio-hold');p=self.req('/api/me',cookie=cookie)['body'];p.update(hours={str(i):[['09:00','17:00']] for i in range(7)},deposit_mode='percent',deposit_amount=20);self.req('/api/profile',p,cookie);self.req('/api/services',{'name':'Cut','price':40,'duration':30},cookie);s=self.req('/api/services',cookie=cookie)['body'][0];d=(datetime.now(timezone.utc)+timedelta(days=2)).date().isoformat();sl=self.req(f'/api/public/studio-hold/slots?service={s["id"]}&date={d}')['body'];book=self.req('/api/public/studio-hold/book',{'service':s['id'],'start':sl[0]['start'],'name':'Client','email':'client@example.test','policy':True})['body'];self.assertEqual(book['status'],'pending')
  with app.tx() as c:c.execute('UPDATE appointments SET hold_until=?',(app.now()-1,))
  r=self.req('/api/dashboard',cookie=cookie)['body'];self.assertEqual(r['appointments'][0]['status'],'cancelled');self.assertEqual(r['appointments'][0]['payment_status'],'expired');self.assertEqual(r['appointments'][0]['customer_id'],r['customers'][0]['id']);self.assertEqual(r['customers'][0]['cancellations'],1)

class PoolTest(unittest.TestCase):
 def test_connections_are_reused_but_never_shared_while_leased(self):
  created=[]
  class Raw:
   closed=False
   def __init__(self):self.rollbacks=0
   def rollback(self):self.rollbacks+=1
   def close(self):self.closed=True
  def create(*a,**k):r=Raw();created.append(r);return r
  fake=SimpleNamespace(connect=create,Error=Exception)
  with patch.dict(sys.modules,{'psycopg':fake}),patch.object(postgres_db,'_pool',__import__('collections').defaultdict(list)):
   a=postgres_db.connect('test-url');b=postgres_db.connect('test-url');self.assertIsNot(a.raw,b.raw);a.close();c=postgres_db.connect('test-url');self.assertIs(c.raw,a.raw);self.assertEqual(len(created),2);self.assertGreater(c.raw.rollbacks,0);b.close();c.close();c.close();self.assertEqual(len(postgres_db._pool['test-url']),2)
 def test_pg_snapshot_single_statement(self):
  profile={'id':7,'hours':'{"0": []}'};result={'profile':profile,**{name:[] for name in app.DASHBOARD_QUERIES}};calls=[]
  class Conn:
   def execute(self,sql,params):calls.append((sql,params));return SimpleNamespace(fetchone=lambda:{'snapshot':result})
  with patch.object(app,'DATABASE_URL','test-url'):
   out=app.dashboard_snapshot(Conn(),7)
  self.assertEqual(len(calls),1);self.assertIn("to_jsonb(p)-'password'",calls[0][0]);self.assertEqual(calls[0][1],(7,)*6);self.assertEqual(out['profile']['hours'],{'0':[]})

if __name__=='__main__':unittest.main()
