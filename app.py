"""Local-first appointment platform. Standard library only."""
import os, json, sqlite3, secrets, hashlib, hmac, re, time, threading, csv, io, logging
from pathlib import Path
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote
from http.cookies import SimpleCookie
from decimal import Decimal, InvalidOperation

ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('VELORA_DB',ROOT/'data'/'velora.sqlite3'))
BASE=os.environ.get('VELORA_BASE_URL','http://127.0.0.1:'+os.environ.get('VELORA_PORT','8000')).rstrip('/')
SECURE=os.environ.get('VELORA_SECURE_COOKIE','0')=='1'
TEST_PAY=os.environ.get('VELORA_TEST_PAYMENTS','1')=='1'
STATUSES=['pending','confirmed','completed','cancelled','no-show']
CURRENCIES=['USD','EUR','GBP','ILS','CAD','AUD','CHF','SEK','NOK','DKK','PLN']
DEFAULT_HOURS={str(i):[['09:00','17:00']] if i<5 else [] for i in range(7)}
class Error(Exception):
 def __init__(self,msg,status=400): self.status=status; super().__init__(msg)
def now(): return int(time.time())
def tok(): return secrets.token_urlsafe(32)
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def password(p):
 salt=secrets.token_hex(16); return salt+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def verify(p,s):
 salt,val=s.split(':'); return hmac.compare_digest(val,hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex())
def connect():
 c=sqlite3.connect(DB,timeout=10,isolation_level=None); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
@contextmanager
def tx():
 c=connect()
 try:
  c.execute('BEGIN IMMEDIATE'); yield c; c.commit()
 except: c.rollback(); raise
 finally: c.close()
def init():
 DB.parent.mkdir(parents=True,exist_ok=True)
 c=connect(); c.execute('PRAGMA journal_mode=WAL'); c.execute('CREATE TABLE IF NOT EXISTS migrations(version TEXT PRIMARY KEY)')
 for p in sorted((ROOT/'migrations').glob('*.sql')):
  if not c.execute('SELECT 1 FROM migrations WHERE version=?',(p.name,)).fetchone(): c.executescript('BEGIN IMMEDIATE;\n'+p.read_text()+f"\nINSERT INTO migrations VALUES('{p.name}');\nCOMMIT;")
 c.close()
def rows(c,q,p=()): return [dict(r) for r in c.execute(q,p)]
def one(c,q,p=(),message='Not found'):
 r=c.execute(q,p).fetchone()
 if r is None: raise Error(message,404)
 return dict(r)
def txt(d,k,n=200,required=True):
 v=d.get(k,'');
 if not isinstance(v,str) or len(v)>n or (required and not v.strip()): raise Error('Invalid '+k)
 return v.strip()
def num(d,k,lo,hi,default=None):
 v=d.get(k,default)
 if isinstance(v,bool) or not re.fullmatch(r'-?\d+',str(v)): raise Error('Invalid '+k)
 v=int(v)
 if not lo<=v<=hi: raise Error('Invalid '+k)
 return v
def money(d,k):
 try:
  a=Decimal(str(d.get(k,0))); v=a*100
  if not v.is_finite() or v!=v.to_integral_value() or not 0<=v<=100000000: raise ValueError()
  return int(v)
 except (ValueError,InvalidOperation): raise Error('Invalid '+k)
def email(d,k='email'):
 v=txt(d,k,254).lower()
 if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v): raise Error('Invalid email')
 return v
def passval(d):
 p=txt(d,'password',128)
 if len(p)<10: raise Error('Use at least 10 characters for your password')
 return p
def zone(s):
 try: return ZoneInfo(s)
 except Exception: raise Error('Invalid IANA time zone')
def localdt(s,z):
 try:
  d=datetime.fromisoformat(s)
  if d.tzinfo is not None: return int(d.timestamp())
  a=d.replace(tzinfo=z,fold=0); b=d.replace(tzinfo=z,fold=1)
  if a.utcoffset()!=b.utcoffset(): raise Error('Ambiguous or nonexistent local time; choose a different time')
  return int(a.timestamp())
 except (ValueError,TypeError,OverflowError): raise Error('Invalid date/time')
def day(s):
 try: return date.fromisoformat(s)
 except (TypeError,ValueError): raise Error('Invalid date')
def hh(s):
 if not isinstance(s,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',s): raise Error('Invalid working time')
 return int(s[:2])*60+int(s[3:])
def validate_hours(v):
 if not isinstance(v,dict) or set(v)!=set(DEFAULT_HOURS): raise Error('Set all seven weekdays')
 for intervals in v.values():
  if not isinstance(intervals,list) or len(intervals)>6: raise Error('Invalid working intervals')
  last=-1
  for pair in intervals:
   if not isinstance(pair,list) or len(pair)!=2: raise Error('Invalid working interval')
   a,b=map(hh,pair)
   if a>=b or a<last: raise Error('Working intervals must be sorted and not overlap')
   last=b
 return json.dumps(v)
def profile(c,a):
 r=one(c,'SELECT * FROM accounts WHERE id=?',(a,)); r.pop('password'); r['hours']=json.loads(r['hours']); return r
def notify(c,recipient,subject,body):
 if recipient: c.execute('INSERT INTO outbox(recipient,subject,body,created) VALUES(?,?,?,?)',(recipient,subject,body,now()))
def expire(c): c.execute("UPDATE appointments SET status='cancelled',payment_status='expired' WHERE status='pending' AND hold_until IS NOT NULL AND hold_until<=?",(now(),))
def service(c,a,id,active=False): return one(c,'SELECT * FROM services WHERE account=? AND id=?'+(' AND active=1' if active else ''),(a,id))
def slots(c,p,s,d,exclude=0):
 z=zone(p['zone']); today=datetime.now(z).date(); dt=day(d)
 if dt<today or dt>today+timedelta(days=180): return []
 dur=(s['duration']+s['buffer'])*60; result=[]
 midnight=datetime.combine(dt,datetime.min.time())
 # Generate on wall-clock grid; skip ambiguous/nonexistent times, require entire service within interval.
 for interval in p['hours'][str(dt.weekday())]:
  lo,hi=map(hh,interval)
  for m in range(lo,hi,15):
   if m+(dur//60)>hi: break
   try:
    start=localdt((midnight+timedelta(minutes=m)).isoformat(),z); end=localdt((midnight+timedelta(minutes=m+dur//60)).isoformat(),z)
   except Error: continue
   if start<=now() or end-start!=dur: continue
   if c.execute("SELECT 1 FROM appointments WHERE account=? AND id<>? AND status<>'cancelled' AND start<? AND end>? UNION ALL SELECT 1 FROM blocks WHERE account=? AND start<? AND end>? LIMIT 1",(p['id'],exclude,end,start,p['id'],end,start)).fetchone(): continue
   result.append({'start':start,'label':f'{m//60:02}:{m%60:02}'})
 return result
def checkslot(c,p,s,start,exclude=0):
 d=datetime.fromtimestamp(start,zone(p['zone'])).date().isoformat()
 if start not in {i['start'] for i in slots(c,p,s,d,exclude)}: raise Error('This time is no longer available. Choose another.',409)
def appointment(c,a,id):
 return one(c,'SELECT ap.*,co.name customer_name,co.email customer_email,co.phone customer_phone FROM appointments ap LEFT JOIN customers co ON co.id=ap.customer WHERE ap.account=? AND ap.id=?',(a,id))
def message(c,ap,subject):
 p=profile(c,ap['account']); local=datetime.fromtimestamp(ap['start'],zone(p['zone'])).strftime('%Y-%m-%d %H:%M'); notify(c,ap['customer_email'],subject,f"{p['business']} — {ap['service_name']}\n{local} ({p['zone']})\nStatus: {ap['status']}\nManage: {BASE}/manage/{ap['token']}")
def booking(c,p,d,manual=False):
 if not manual and d.get('policy') not in ('on',True): raise Error('Review the cancellation conditions before booking')
 a=p['id']; s=service(c,a,num(d,'service',1,2**31-1),True); start=num(d,'start',1,4102444800); checkslot(c,p,s,start)
 name=txt(d,'name',120); em=email(d); phone=txt(d,'phone',60,False)
 cust=c.execute('SELECT id FROM customers WHERE account=? AND email=?',(a,em)).fetchone()
 if cust: cid=cust['id']
 else: cid=c.execute('INSERT INTO customers(account,name,email,phone) VALUES(?,?,?,?)',(a,name,em,phone)).lastrowid
 code=txt(d,'source_code',100,False); reported=txt(d,'reported',100,False)
 src=c.execute('SELECT name FROM sources WHERE account=? AND code=?',(a,code)).fetchone() if code else None
 source,attr=(src['name'],'link') if src else (reported,'reported') if reported else ('Unknown','unknown')
 deposit=0
 if not manual and p['deposit_mode']!='none':
  if not TEST_PAY: raise Error('Deposits unavailable in this environment',503)
  deposit=min(s['price'],p['deposit_amount'] if p['deposit_mode']=='fixed' else (s['price']*p['deposit_amount']+50)//100)
 t=tok(); status='pending' if deposit else 'confirmed'; pay='awaiting_test' if deposit else 'not_required'
 id=c.execute('INSERT INTO appointments(account,customer,service,service_name,start,end,price,currency,status,source,attribution,token,deposit,payment_status,hold_until,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(a,cid,s['id'],s['name'],start,start+(s['duration']+s['buffer'])*60,s['price'],p['currency'],status,source,attr,t,deposit,pay,now()+1200 if deposit else None,now())).lastrowid
 ap=appointment(c,a,id); message(c,ap,'Booking received' if deposit else 'Booking confirmed'); return ap

def session(c,a):
 t=tok(); c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(t),a,now()+86400*14)); return t

def original_service(c,ap):
 s=service(c,ap['account'],ap['service']); s['duration']=(ap['end']-ap['start'])//60; s['buffer']=0; return s

def public_ap(ap,p):
 return {k:ap[k] for k in ['service','service_name','start','end','price','currency','status','token','deposit','payment_status','test_paid']}|{'business':p['business'],'zone':p['zone'],'policy':p['policy'],'notice':p['notice'],'can_change':ap['status'] in ['pending','confirmed'] and ap['start']-now()>=p['notice']*3600,'slug':p['slug'],'test_payments':TEST_PAY}

def reminders():
 while True:
  try:
   with tx() as c:
    expire(c)
    for r in rows(c,"SELECT id,account FROM appointments WHERE status='confirmed' AND reminded=0 AND start>? AND start<=?",(now(),now()+86400)):
     ap=appointment(c,r['account'],r['id']); message(c,ap,'Appointment reminder'); c.execute('UPDATE appointments SET reminded=1 WHERE id=?',(r['id'],))
  except Exception: logging.exception('Reminder worker')
  time.sleep(60)

RATE={}; LOCK=threading.Lock()
def limit(ip,key,maxcount):
 with LOCK:
  t=now(); bucket=t//60
  if len(RATE)>10000: RATE.clear()
  k=(ip,key,bucket); RATE[k]=RATE.get(k,0)+1
  if RATE[k]>maxcount: raise Error('Too many requests. Try again shortly.',429)

class Handler(BaseHTTPRequestHandler):
 def log_message(self,fmt,*args): pass # avoid logging booking tokens or personal data
 def send(self,status,data,ctype='application/json; charset=utf-8',cookie=None,extra=None):
  if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False).encode() if ctype.startswith('application/json') else data.encode()
  self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
  if cookie is not None: self.send_header('Set-Cookie',f'velora={cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age={1209600 if cookie else 0}'+('; Secure' if SECURE else ''))
  if extra:
   for k,v in extra.items(): self.send_header(k,v)
  self.end_headers(); self.wfile.write(data)
 def do_GET(self): self.handle_request(False)
 def do_POST(self): self.handle_request(True)
 def handle_request(self,post):
  try:
   u=urlparse(self.path); path=u.path; q={k:v[0] for k,v in parse_qs(u.query).items()}; d={}
   if not path.startswith('/api/'):
    if post: raise Error('Not found',404)
    files={'/static/style.css':('style.css','text/css; charset=utf-8'),'/static/app.js':('app.js','text/javascript; charset=utf-8')}
    if path in files: f,ct=files[path]; return self.send(200,(ROOT/'static'/f).read_bytes(),ct)
    if path=='/' or re.fullmatch(r'/(?:b|manage|reset)/[A-Za-z0-9_-]+',path): return self.send(200,(ROOT/'static'/'index.html').read_bytes(),'text/html; charset=utf-8')
    raise Error('Not found',404)
   if post:
    if self.headers.get('Origin') not in (None,BASE): raise Error('Invalid request origin',403)
    if self.headers.get('Content-Type','').split(';')[0]!='application/json': raise Error('Expected JSON',415)
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=65536: raise Error('Invalid request size',413)
    d=json.loads(self.rfile.read(n));
    if not isinstance(d,dict): raise Error('Expected an object')
   limit(self.client_address[0], 'auth' if path.startswith('/api/auth/') else 'write' if post else 'read', 15 if path.startswith('/api/auth/') else 90 if post else 300)
   cookie=SimpleCookie(self.headers.get('Cookie','')); t=cookie['velora'].value if 'velora' in cookie else ''
   with tx() as c:
    expire(c); user=c.execute('SELECT account FROM sessions WHERE token=? AND expires>?',(digest(t),now())).fetchone(); a=user['account'] if user else None
    result, newcookie, ct, extra=self.route(c,path,q,d,post,a,t)
   self.send(200,result,ct,newcookie,extra)
  except Error as e: self.send(e.status,{'error':str(e)})
  except (ValueError,TypeError,KeyError,OverflowError): self.send(400,{'error':'Invalid request'})
  except sqlite3.IntegrityError: self.send(409,{'error':'This record already exists or is in use'})
  except Exception: logging.exception('Request failed'); self.send(500,{'error':'Unexpected server error'})
 def route(self,c,path,q,d,post,a,t):
  def ok(x=None,cookie=None): return (x if x is not None else {'ok':True},cookie,'application/json; charset=utf-8',None)
  if path=='/api/auth/register' and post:
   em=email(d); pw=passval(d); business=txt(d,'business',120); pro=txt(d,'professional',120); slug=txt(d,'slug',64)
   if not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,63}',slug): raise Error('Use a lowercase URL slug (3–64 characters)')
   a=c.execute('INSERT INTO accounts(email,password,business,professional,slug,hours) VALUES(?,?,?,?,?,?)',(em,password(pw),business,pro,slug,json.dumps(DEFAULT_HOURS))).lastrowid
   for name in ['Instagram','Google','Paid advertising','Referrals','Website']: c.execute('INSERT INTO sources(account,name,code) VALUES(?,?,?)',(a,name,tok()[:16]))
   c.execute('DELETE FROM sessions WHERE token=?',(digest(t),)); return ok(profile(c,a),session(c,a))
  if path=='/api/auth/login' and post:
   em=email(d); pw=txt(d,'password',128); r=c.execute('SELECT * FROM accounts WHERE email=?',(em,)).fetchone()
   if not r or not verify(pw,r['password']): raise Error('Incorrect email or password',401)
   c.execute('DELETE FROM sessions WHERE token=?',(digest(t),)); return ok(profile(c,r['id']),session(c,r['id']))
  if path=='/api/auth/logout' and post: c.execute('DELETE FROM sessions WHERE token=?',(digest(t),)); return ok(cookie='')
  if path=='/api/auth/forgot' and post:
   em=email(d); r=c.execute('SELECT id FROM accounts WHERE email=?',(em,)).fetchone()
   if r:
    key=tok(); c.execute('DELETE FROM resets WHERE account=?',(r['id'],)); c.execute('INSERT INTO resets VALUES(?,?,?)',(digest(key),r['id'],now()+3600)); notify(c,em,'Reset your password',f'{BASE}/reset/{key}\nValid for one hour.')
   return ok()
  if path=='/api/auth/reset' and post:
   key=txt(d,'token',100); pw=passval(d); r=one(c,'SELECT account FROM resets WHERE token=? AND expires>?',(digest(key),now()),'Reset link invalid or expired'); c.execute('UPDATE accounts SET password=? WHERE id=?',(password(pw),r['account'])); c.execute('DELETE FROM resets WHERE account=?',(r['account'],)); c.execute('DELETE FROM sessions WHERE account=?',(r['account'],)); return ok()
  if path.startswith('/api/public/'):
   parts=path.split('/'); slug=parts[3]; action=parts[4] if len(parts)>4 else ''; p=profile(c,one(c,'SELECT id FROM accounts WHERE slug=?',(slug,))['id'])
   if action=='' and not post: return ok({k:p[k] for k in ['business','professional','slug','contact','currency','zone','locale','policy','notice','deposit_mode','deposit_amount']}|{'services':rows(c,'SELECT id,name,description,price,duration,buffer FROM services WHERE account=? AND active=1',(p['id'],)),'test_payments':TEST_PAY})
   if action=='slots' and not post: return ok(slots(c,p,service(c,p['id'],num(q,'service',1,2**31-1),True),q.get('date','')))
   if action=='book' and post: return ok(public_ap(booking(c,p,d),p))
  if path.startswith('/api/manage/'):
   parts=path.split('/'); key=parts[3]; action=parts[4] if len(parts)>4 else ''; r=one(c,'SELECT account,id FROM appointments WHERE token=?',(key,)); ap=appointment(c,r['account'],r['id']); p=profile(c,r['account'])
   if action=='' and not post: return ok(public_ap(ap,p))
   if action=='pay' and post:
    if not TEST_PAY: raise Error('Test payment disabled',403)
    # Local-only simulator; no external webhook or card details accepted. Event ID is server-derived.
    if ap['payment_status']=='test_paid': return ok(public_ap(ap,p))
    if ap['status']!='pending' or ap['payment_status']!='awaiting_test': raise Error('Payment not available',409)
    c.execute('INSERT INTO payment_events VALUES(?,?,?)',('local:'+digest(key),ap['id'],now())); c.execute("UPDATE appointments SET status='confirmed',payment_status='test_paid',test_paid=deposit,hold_until=NULL WHERE id=?",(ap['id'],)); ap=appointment(c,r['account'],r['id']); message(c,ap,'Booking confirmed (test deposit)'); return ok(public_ap(ap,p))
   if not public_ap(ap,p)['can_change']: raise Error('Changes are no longer available',409)
   if action=='slots' and not post: return ok(slots(c,p,original_service(c,ap),q.get('date',''),ap['id']))
   if action in ('cancel','reschedule') and post:
    if action=='cancel': c.execute("UPDATE appointments SET status='cancelled',payment_status=CASE WHEN payment_status='awaiting_test' THEN 'void' WHEN payment_status='test_paid' THEN 'test_refund_review' ELSE payment_status END,hold_until=NULL WHERE id=?",(ap['id'],))
    else:
     s=original_service(c,ap); start=num(d,'start',1,4102444800); checkslot(c,p,s,start,ap['id']); c.execute('UPDATE appointments SET start=?,end=?,reminded=0 WHERE id=?',(start,start+(s['duration']+s['buffer'])*60,ap['id']))
    ap=appointment(c,r['account'],r['id']); message(c,ap,'Booking cancelled' if action=='cancel' else 'Booking rescheduled'); return ok(public_ap(ap,p))
  if not a: raise Error('Please sign in',401)
  p=profile(c,a)
  if path=='/api/me' and not post: return ok(p)
  if path=='/api/profile' and post:
   curr=txt(d,'currency',3); z=txt(d,'zone',100); zone(z); mode=txt(d,'deposit_mode',20); locale=txt(d,'locale',20)
   if curr not in CURRENCIES or mode not in ('none','fixed','percent') or locale not in ('en-US','en-GB','de-DE','fr-FR','he-IL'): raise Error('Invalid settings')
   if curr!=p['currency'] and c.execute('SELECT 1 FROM services WHERE account=?',(a,)).fetchone(): raise Error('Currency cannot change after services have been created')
   amount=money(d,'deposit_amount') if mode=='fixed' else num(d,'deposit_amount',0,100,0) if mode=='percent' else 0
   if mode!='none' and (not TEST_PAY or amount<=0): raise Error('Enter a positive test deposit amount')
   c.execute('UPDATE accounts SET business=?,professional=?,contact=?,currency=?,zone=?,locale=?,hours=?,policy=?,notice=?,deposit_mode=?,deposit_amount=? WHERE id=?',(txt(d,'business',120),txt(d,'professional',120),txt(d,'contact',200,False),curr,z,locale,validate_hours(d['hours']),txt(d,'policy',2000),num(d,'notice',0,720),mode,amount,a)); return ok(profile(c,a))
  if path=='/api/services':
   if not post: return ok(rows(c,'SELECT * FROM services WHERE account=? ORDER BY id DESC',(a,)))
   v=(txt(d,'name',120),txt(d,'description',1000,False),money(d,'price'),num(d,'duration',5,720),num(d,'buffer',0,180,0),num(d,'active',0,1,1))
   if d.get('id'): service(c,a,num(d,'id',1,2**31-1)); c.execute('UPDATE services SET name=?,description=?,price=?,duration=?,buffer=?,active=? WHERE account=? AND id=?',v+(a,d['id']))
   else: c.execute('INSERT INTO services(name,description,price,duration,buffer,active,account) VALUES(?,?,?,?,?,?,?)',v+(a,))
   return ok()
  if path=='/api/blocks':
   if not post: return ok(rows(c,'SELECT * FROM blocks WHERE account=? ORDER BY start',(a,)))
   if d.get('delete'): c.execute('DELETE FROM blocks WHERE account=? AND id=?',(a,num(d,'delete',1,2**31-1))); return ok()
   start=localdt(txt(d,'start'),zone(p['zone'])); end=localdt(txt(d,'end'),zone(p['zone']))
   if end<=start: raise Error('End must be after start')
   if c.execute("SELECT 1 FROM appointments WHERE account=? AND status IN ('pending','confirmed') AND start<? AND end>?",(a,end,start)).fetchone(): raise Error('An existing booking overlaps this block',409)
   c.execute('INSERT INTO blocks(account,start,end,label) VALUES(?,?,?,?)',(a,start,end,txt(d,'label',120))); return ok()
  if path=='/api/sources':
   if not post: return ok(rows(c,'SELECT * FROM sources WHERE account=? ORDER BY id',(a,)))
   name=txt(d,'name',100); c.execute('INSERT INTO sources(account,name,code) VALUES(?,?,?)',(a,name,tok()[:16])); return ok()
  if path=='/api/slots' and not post:
   exclude=num(q,'appointment',0,2**31-1,0); s=original_service(c,appointment(c,a,exclude)) if exclude else service(c,a,num(q,'service',1,2**31-1),True); return ok(slots(c,p,s,q.get('date',''),exclude))
  if path=='/api/appointments':
   if not post: return ok(rows(c,'SELECT ap.id,ap.service,ap.service_name,ap.start,ap.end,ap.price,ap.currency,ap.status,ap.source,ap.attribution,ap.deposit,ap.payment_status,ap.test_paid,ap.paid,co.name customer_name,co.email customer_email,co.phone customer_phone FROM appointments ap LEFT JOIN customers co ON co.id=ap.customer WHERE ap.account=? ORDER BY ap.start DESC',(a,)))
   if not d.get('id'): return ok({'id':booking(c,p,d,True)['id']})
   ap=appointment(c,a,num(d,'id',1,2**31-1)); action=txt(d,'action',30)
   if action=='status':
    st=txt(d,'status',30)
    if st not in STATUSES or (ap['status']=='cancelled' and st!='cancelled'): raise Error('Invalid status transition')
    if st=='pending' and ap['status']!='pending': raise Error('Cannot reopen as pending')
    if ap['payment_status']=='awaiting_test' and st not in ('pending','cancelled'): raise Error('Test deposit is outstanding')
    c.execute("UPDATE appointments SET status=?,hold_until=CASE WHEN ?='cancelled' THEN NULL ELSE hold_until END,payment_status=CASE WHEN ?='cancelled' AND payment_status='awaiting_test' THEN 'void' WHEN ?='cancelled' AND payment_status='test_paid' THEN 'test_refund_review' ELSE payment_status END WHERE id=?",(st,st,st,st,ap['id']))
    if st!=ap['status'] and st in ('cancelled','confirmed'): message(c,appointment(c,a,ap['id']),'Booking '+st)
   elif action=='reschedule':
    if ap['status'] not in ('pending','confirmed'): raise Error('Only upcoming bookings can be moved')
    s=original_service(c,ap); start=num(d,'start',1,4102444800); checkslot(c,p,s,start,ap['id']); c.execute('UPDATE appointments SET start=?,end=?,reminded=0 WHERE id=?',(start,start+(s['duration']+s['buffer'])*60,ap['id'])); message(c,appointment(c,a,ap['id']),'Booking rescheduled')
   elif action=='payment': c.execute('UPDATE appointments SET paid=? WHERE id=?',(money(d,'paid'),ap['id']))
   else: raise Error('Unknown action')
   return ok()
  if path=='/api/customers':
   if not post: return ok(rows(c,"SELECT co.*, (SELECT count(*) FROM appointments WHERE customer=co.id AND status='completed') visits,(SELECT count(*) FROM appointments WHERE customer=co.id AND status='cancelled') cancellations,(SELECT count(*) FROM appointments WHERE customer=co.id AND status='no-show') no_shows FROM customers co WHERE co.account=? ORDER BY co.name",(a,)))
   id=num(d,'id',1,2**31-1); cust=one(c,'SELECT * FROM customers WHERE account=? AND id=?',(a,id))
   if d.get('delete'):
    for ap in rows(c,'SELECT token FROM appointments WHERE account=? AND customer=?',(a,id)):
     c.execute('DELETE FROM outbox WHERE substr(body,-?)=?',(len(ap['token']),ap['token']))
    c.execute('UPDATE appointments SET token=lower(hex(randomblob(32))) WHERE account=? AND customer=?',(a,id)); c.execute('DELETE FROM customers WHERE id=? AND account=?',(id,a))
   else: c.execute('UPDATE customers SET name=?,email=?,phone=? WHERE account=? AND id=?',(txt(d,'name',120),email(d),txt(d,'phone',60,False),a,id))
   return ok()
  if path=='/api/customer-history' and not post: return ok(rows(c,'SELECT id,service_name,start,status,price,currency,source FROM appointments WHERE account=? AND customer=? ORDER BY start DESC',(a,num(q,'id',1,2**31-1))))
  if path=='/api/export' and not post:
   out=io.StringIO(); w=csv.writer(out); w.writerow(['name','email','phone','completed','cancelled','no_show'])
   for r in rows(c,"SELECT co.name,co.email,co.phone,sum(CASE WHEN ap.status='completed' THEN 1 ELSE 0 END),sum(CASE WHEN ap.status='cancelled' THEN 1 ELSE 0 END),sum(CASE WHEN ap.status='no-show' THEN 1 ELSE 0 END) FROM customers co LEFT JOIN appointments ap ON ap.customer=co.id WHERE co.account=? GROUP BY co.id",(a,)):
    w.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for v in r.values()])
   return out.getvalue(),None,'text/csv; charset=utf-8',{'Content-Disposition':'attachment; filename=customers.csv'}
  if path=='/api/analytics' and not post:
   z=zone(p['zone']); lo=day(q.get('from','')); hi=day(q.get('to',''))
   if hi<lo: raise Error('Invalid date range')
   start=int(datetime.combine(lo,datetime.min.time(),z).timestamp()); end=int(datetime.combine(hi+timedelta(days=1),datetime.min.time(),z).timestamp())
   data=rows(c,'SELECT status,source,attribution,price,paid,test_paid FROM appointments WHERE account=? AND start>=? AND start<?',(a,start,end)); counts={s:0 for s in STATUSES}; sources={}; estimated=completed=paid=0
   for r in data:
    counts[r['status']]+=1; key=(r['source'],r['attribution']); x=sources.setdefault(key,{'source':key[0],'attribution':key[1],'bookings':0,'estimated':0,'completed':0,'paid':0,'test_paid':0}); x['bookings']+=1
    if r['status']!='cancelled': x['estimated']+=r['price']; estimated+=r['price']
    if r['status']=='completed': x['completed']+=r['price']; completed+=r['price']
    x['paid']+=r['paid']; paid+=r['paid']; x['test_paid']+=r['test_paid']
   return ok({'total':len(data),'counts':counts,'estimated':estimated,'completed':completed,'paid':paid,'sources':list(sources.values())})
  raise Error('Not found',404)

def main():
 init(); threading.Thread(target=reminders,daemon=True).start(); host=os.environ.get('VELORA_HOST','127.0.0.1'); port=int(os.environ.get('VELORA_PORT','8000')); print(f'Velora running: {BASE}',flush=True); ThreadingHTTPServer((host,port),Handler).serve_forever()
if __name__=='__main__': main()
