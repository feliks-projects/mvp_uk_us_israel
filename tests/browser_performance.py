"""Chromium UI test with actual local backend via a Python transport bridge.
The bridge is necessary in environments where Chromium network access is blocked.
It does not test actual Vercel networking or browser HTTP-cookie transport.
"""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error, http.cookiejar
from pathlib import Path
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]

def http_client(base):
 opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
 def call(path,opts=None):
  opts=opts or {};body=opts.get('body');request=urllib.request.Request(base+path,data=body.encode() if isinstance(body,str) else None,headers=opts.get('headers',{}),method=opts.get('method','GET'))
  try:response=opener.open(request,timeout=10)
  except urllib.error.HTTPError as e:response=e
  with response:return {'status':response.status,'body':response.read().decode()}
 return call

def run():
 with tempfile.TemporaryDirectory() as tmp:
  with socket.socket() as sock:
   sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
  base=f'http://127.0.0.1:{port}';env={**os.environ,'VELORA_DB':str(Path(tmp)/'browser.sqlite'),'VELORA_PORT':str(port),'VELORA_BASE_URL':base}
  env.pop('DATABASE_URL',None);env.pop('POSTGRES_URL',None);env.pop('VERCEL',None)
  server=subprocess.Popen([sys.executable,'app.py'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL)
  try:
   for _ in range(100):
    try:urllib.request.urlopen(base+'/api/health',timeout=.3).close();break
    except OSError:time.sleep(.05)
   else:raise RuntimeError('Local backend not started')
   with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox','--no-proxy-server'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));client=http_client(base)
    page.expose_binding('__velora_request',lambda _source,path,opts:client(path,opts))
    html=(ROOT/'static/index.html').read_text();html=re.sub(r'<link[^>]+rel="stylesheet"[^>]*>','',html);html=re.sub(r'<script[^>]*src="[^"]+"[^>]*></script>','',html)
    page.set_content(html);page.add_style_tag(content=(ROOT/'static/style.css').read_text())
    page.add_script_tag(content="""window.__requests=[];window.__latency=0;
    window.fetch=async (path,opts={})=>{window.__requests.push(path);if(window.__latency)await new Promise(r=>setTimeout(r,window.__latency));const result=await window.__velora_request(path,opts);return {ok:result.status>=200&&result.status<300,status:result.status,json:async()=>JSON.parse(result.body)};};""")
    page.add_script_tag(content=(ROOT/'static/app.js').read_text())
    page.get_by_role('button',name='Create account').click();page.get_by_label('Business name').fill('Studio Iris');page.get_by_label('Your name').fill('Iris');page.get_by_label('Public URL name').fill('studio-iris');page.get_by_label('Email address').fill('iris@example.test');page.get_by_label('Password',exact=True).fill('test-password-123');page.get_by_role('button',name='Create account').click();page.get_by_role('heading',name='Working hours').wait_for()
    page.get_by_label('Saturday').fill('09:00-17:00');page.get_by_label('Sunday').fill('09:00-17:00');page.get_by_role('button',name='Save changes').click();page.get_by_text('Settings saved',exact=True).wait_for()
    page.get_by_role('button',name='Services',exact=True).click();page.get_by_role('button',name='Add service',exact=True).click();page.get_by_label('Name',exact=True).fill('Haircut');page.get_by_label('Price',exact=True).fill('45');page.get_by_role('button',name='Save changes').click();page.get_by_role('heading',name='Haircut').wait_for();page.wait_for_function('!snapshotPromise')
    page.evaluate('window.__requests=[]');headings={'overview':'Hello, Iris.','calendar':'Calendar','services':'Services','customers':'Customers','sources':'Booking links','analytics':'Analytics','settings':'Settings'}
    results=[]
    for key,heading in headings.items():
     result=page.evaluate('''key=>{const start=performance.now();document.querySelector('[data-action="nav"][data-page="'+key+'"]').click();return {ms:performance.now()-start,h:document.querySelector('main h1').textContent}}''',key)
     assert result['h']==heading,(key,result);results.append(result['ms'])
    assert page.evaluate('window.__requests.length')==0,'Cached navigation unexpectedly called API'
    page.evaluate('window.__latency=4000;snapshotAt=Date.now()-31000;window.__requests=[]')
    r=page.evaluate('''()=>{let t=performance.now();document.querySelector('[data-page="calendar"]').click();return {ms:performance.now()-t,h:document.querySelector('main h1').textContent}}''');assert r['h']=='Calendar' and r['ms']<500,r
    page.get_by_role('button',name='Services',exact=True).click();page.get_by_role('heading',name='Haircut').wait_for();page.get_by_role('button',name='Analytics',exact=True).click();page.get_by_role('heading',name='Value by acquisition source').wait_for();assert page.evaluate('window.__requests.length')==1;assert page.evaluate('!!snapshotPromise');page.wait_for_function('!snapshotPromise',timeout=10000);page.evaluate('window.__latency=0')
    # External booking appears via the explicit refresh; the server validates the slot.
    public=http_client(base);business=json.loads(public('/api/public/studio-iris')['body']);service=business['services'][0];d=(datetime.now(timezone.utc)+timedelta(days=2)).date().isoformat();slots=json.loads(public(f'/api/public/studio-iris/slots?service={service["id"]}&date={d}')['body']);book=public('/api/public/studio-iris/book',{'method':'POST','headers':{'Content-Type':'application/json'},'body':json.dumps({'service':service['id'],'start':slots[0]['start'],'name':'Client A','email':'client@example.test','policy':True})});assert book['status']==200,book
    page.get_by_role('button',name='Calendar',exact=True).click();page.get_by_role('button',name='Refresh',exact=True).click();page.get_by_text('Client A',exact=True).first.wait_for();page.get_by_role('button',name='Manage',exact=True).click();page.get_by_label('Status').select_option('completed');page.get_by_role('button',name='Save status').click();page.get_by_text('Status updated',exact=True).wait_for();page.get_by_role('button',name='Analytics',exact=True).click();assert '45.00' in page.locator('table').inner_text()
    for w in [1440,390]:
     page.set_viewport_size({'width':w,'height':844})
     for key in ['overview','calendar','services','customers','sources','analytics','settings']:
      page.evaluate('''key=>document.querySelector('[data-page="'+key+'"]').click()''',key)
      assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),(w,key,page.evaluate('document.documentElement.scrollWidth'))
    assert not errors,errors
    print('Chromium UI + local HTTP bridge: registration, settings, service, all 7 cached sections, non-blocking 4-second API refresh, external booking, status update, analytics, desktop/mobile widths passed.')
    print(f'Cached navigation: max {max(results):.1f} ms (local test); stale navigation: {r["ms"]:.1f} ms while 4000 ms API delay in flight.')
    browser.close()
  finally:server.terminate();server.wait(timeout=5)

if __name__=='__main__':run()
