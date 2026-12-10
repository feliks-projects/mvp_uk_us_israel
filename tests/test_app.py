import unittest, tempfile, threading, json, urllib.request, urllib.error, http.cookiejar
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import app

class Client:
 def __init__(self,base): self.base=base; self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
 def call(self,path,data=None,status=200,headers=None):
  req=urllib.request.Request(self.base+'/api'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json',**(headers or {})})
  try: r=self.opener.open(req,timeout=10)
  except urllib.error.HTTPError as e: r=e
  with r:
   raw=r.read(); assert r.status==status,(path,r.status,raw)
   return json.loads(raw) if r.headers.get_content_type()=='application/json' else raw.decode()
class Integration(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();app.DB=Path(self.tmp.name)/'test.sqlite';app.RATE.clear();app.init();self.srv=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler);self.base='http://127.0.0.1:'+str(self.srv.server_port);app.BASE=self.base;self.thread=threading.Thread(target=self.srv.serve_forever,daemon=True);self.thread.start();self.pro=Client(self.base);self.pub=Client(self.base);self.other=Client(self.base)
  self.p=self.reg(self.pro,'one');self.other_p=self.reg(self.other,'two'); self.p['hours']={str(i):[['09:00','17:00']] for i in range(7)};self.p['notice']=0;self.pro.call('/profile',self.p);self.pro.call('/services',{'name':'Haircut','description':'Trim','price':'50.00','duration':30,'buffer':15,'active':1});self.s=self.pro.call('/services')[0];self.day=(datetime.now(timezone.utc)+timedelta(days=2)).date().isoformat();self.slots=self.pub.call('/public/one/slots?service='+str(self.s['id'])+'&date='+self.day)
 def tearDown(self): self.srv.shutdown();self.srv.server_close();self.thread.join();self.tmp.cleanup()
 def reg(self,c,slug): return c.call('/auth/register',{'email':slug+'@example.test','password':'test-password-123','business':slug,'professional':'Jane','slug':slug})
 def book(self,slot=0,**extra): return {'service':self.s['id'],'start':self.slots[slot]['start'],'name':'Client','email':'client@example.test','phone':'','policy':True,**extra}
 def test_workflow_attribution_analytics_export_isolation_persistence(self):
  src=self.pro.call('/sources')[0];a=self.pub.call('/public/one/book',self.book(source_code=src['code'])); self.assertEqual(a['status'],'confirmed');ap=self.pro.call('/appointments')[0];self.assertEqual((ap['source'],ap['attribution']),('Instagram','link'));self.other.call('/appointments',{'id':ap['id'],'action':'status','status':'completed'},404);self.assertEqual(self.other.call('/customers'),[]); self.pub.call('/public/one/book',self.book(3,email='unknown@example.test'));self.pub.call('/public/one/book',self.book(6,email='reported@example.test',reported='Friend'));self.pro.call('/appointments',{'id':ap['id'],'action':'status','status':'completed'});self.pro.call('/appointments',{'id':ap['id'],'action':'payment','paid':'40.00'});stats=self.pro.call('/analytics?from='+self.day+'&to='+self.day);self.assertEqual((stats['total'],stats['completed'],stats['paid']),(3,5000,4000));self.assertEqual({s['attribution'] for s in stats['sources']},{'link','unknown','reported'});self.assertIn('client@example.test',self.pro.call('/export'));self.assertNotIn('client@example.test',self.other.call('/export'));app.init();self.assertEqual(len(self.pro.call('/appointments')),3)
 def test_concurrent_and_overlap(self):
  def req(i):
   cl=Client(self.base)
   try: cl.call('/public/one/book',self.book(i,email=f'client{i}@example.test'));return 200
   except AssertionError as e: return e.args[0][1]
  with ThreadPoolExecutor(max_workers=2) as ex: result=list(ex.map(req,[0,1]))
  self.assertEqual(sorted(result),[200,409]);self.assertEqual(len(self.pro.call('/appointments')),1)
 def test_change_cancel_and_blocks(self):
  a=self.pub.call('/public/one/book',self.book()); key=a['token'];m=self.pub.call('/manage/'+key+'/reschedule',{'start':self.slots[5]['start']});self.assertEqual(m['start'],self.slots[5]['start']);self.pub.call('/manage/'+key+'/cancel',{});self.assertEqual(self.pro.call('/appointments')[0]['status'],'cancelled');self.pro.call('/blocks',{'label':'Lunch','start':self.day+'T09:00','end':self.day+'T10:00'});result=self.pub.call('/public/one/slots?service='+str(self.s['id'])+'&date='+self.day);self.assertEqual(result[0]['label'],'10:00');self.pro.call('/services',{'id':self.s['id'],'name':'Updated','price':60,'duration':60,'buffer':0,'active':0});self.assertEqual(self.pub.call('/public/one')['services'],[])
 def test_deposit_idempotence_and_local_mail(self):
  self.p.update(deposit_mode='percent',deposit_amount=20);self.pro.call('/profile',self.p);a=self.pub.call('/public/one/book',self.book());self.assertEqual((a['status'],a['deposit']),('pending',1000));key=a['token'];self.pub.call('/manage/'+key+'/pay',{});self.pub.call('/manage/'+key+'/pay',{});ap=self.pro.call('/appointments')[0];self.assertEqual((ap['status'],ap['test_paid'],ap['paid']),('confirmed',1000,0));c=app.connect();self.assertEqual(c.execute('SELECT count(*) FROM payment_events').fetchone()[0],1);self.assertEqual(c.execute('SELECT count(*) FROM outbox').fetchone()[0],2);c.close()
 def test_auth_reset_csrf_and_delete(self):
  self.pro.call('/profile',self.p,403,{'Origin':'https://other.invalid'});self.pub.call('/customers',status=401);a=self.pub.call('/public/one/book',self.book());cid=self.pro.call('/customers')[0]['id'];self.other.call('/customers',{'id':cid,'delete':True},404);self.pro.call('/customers',{'id':cid,'delete':True});self.assertEqual(self.pro.call('/customers'),[]);self.pub.call('/manage/'+a['token'],status=404);self.pub.call('/auth/forgot',{'email':'one@example.test'});c=app.connect();body=c.execute("SELECT body FROM outbox WHERE subject='Reset your password'").fetchone()[0];c.close();key=body.split('/reset/')[1].splitlines()[0];self.pub.call('/auth/reset',{'token':key,'password':'new-password-123'});self.pro.call('/me',status=401);self.pro.call('/auth/login',{'email':'one@example.test','password':'new-password-123'});self.pub.call('/auth/reset',{'token':key,'password':'other-password-123'},404)
 def test_dst(self):
  z=app.zone('America/New_York');self.assertRaises(app.Error,app.localdt,'2027-03-14T02:30',z);self.assertRaises(app.Error,app.localdt,'2027-11-07T01:30',z);self.assertEqual(app.localdt('2027-03-14T03:30',z)-app.localdt('2027-03-14T01:30',z),3600)
if __name__=='__main__': unittest.main()
