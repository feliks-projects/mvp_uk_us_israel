"""Optional browser smoke tests. Requires Playwright and local Chromium."""
import os, subprocess, sys, tempfile, time, urllib.request, socket
from pathlib import Path
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
with socket.socket() as sock:
 sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
base=f'http://127.0.0.1:{port}'
with tempfile.TemporaryDirectory() as tmp:
 env={**os.environ,'VELORA_DB':str(Path(tmp)/'browser.sqlite'),'VELORA_PORT':str(port),'VELORA_BASE_URL':base}
 def launch():
  p=subprocess.Popen([sys.executable,'app.py'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL)
  for _ in range(100):
   try: urllib.request.urlopen(base,timeout=.3).close();return p
   except OSError: time.sleep(.1)
  p.terminate();raise RuntimeError('Server did not start')
 server=launch()
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox']); context=browser.new_context(viewport={'width':1440,'height':1000}); page=context.new_page(); errors=[];page.on('pageerror',lambda err:errors.append(str(err)));page.goto(base);page.get_by_role('button',name='Create account').click();page.get_by_label('Business name').fill('Studio Iris');page.get_by_label('Your name').fill('Iris');page.get_by_label('Public URL name').fill('studio-iris');page.get_by_label('Email address').fill('iris@example.test');page.get_by_label('Password',exact=True).fill('test-password-123');page.get_by_role('button',name='Create account').click();page.get_by_role('heading',name='Settings',exact=True).wait_for();page.get_by_label('Minimum cancellation / change notice (hours)').fill('0');page.get_by_label('Saturday').fill('09:00-17:00');page.get_by_label('Sunday').fill('09:00-17:00');page.get_by_role('button',name='Save changes').click();page.get_by_text('Settings saved').wait_for();page.get_by_role('button',name='Services',exact=True).click();page.get_by_role('button',name='Add service',exact=True).click();page.get_by_label('Name',exact=True).fill('Haircut');page.get_by_label('Price',exact=True).fill('45');page.get_by_role('button',name='Save changes').click();page.get_by_role('heading',name='Haircut').wait_for();page.get_by_role('button',name='Booking links').click();page.get_by_role('heading',name='Booking links').wait_for();tracked=page.locator('.source-link code').first.inner_text();
   mobile=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True);cust=mobile.new_page();cust.on('pageerror',lambda err:errors.append(str(err)));cust.goto(tracked);cust.get_by_role('radio').check();tomorrow=(datetime.now(timezone.utc)+timedelta(days=2)).date().isoformat();cust.get_by_label('Appointment date').fill(tomorrow);cust.locator('.slot').first.wait_for();cust.locator('.slot').first.click();cust.get_by_label('Full name').fill('Client A');cust.get_by_label('Email address').fill('client@example.test');cust.get_by_role('checkbox').check();assert cust.evaluate('document.documentElement.scrollWidth <= innerWidth');cust.get_by_role('button',name='Confirm appointment').click();cust.get_by_role('heading',name='You’re booked.').wait_for();page.get_by_role('button',name='Calendar',exact=True).click();page.get_by_role('button',name='Refresh',exact=True).click();page.get_by_text('Client A',exact=True).first.wait_for();page.get_by_role('button',name='Manage',exact=True).click();page.get_by_label('Status').select_option('completed');page.get_by_role('button',name='Save status').click();page.get_by_text('Status updated').wait_for();page.get_by_role('button',name='Analytics',exact=True).click();page.get_by_role('heading',name='Value by acquisition source').wait_for();assert 'Instagram' in page.locator('table').inner_text();assert '$45.00' in page.locator('table').inner_text();assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');
   server.terminate();server.wait(timeout=5);server=launch();page.reload();page.get_by_role('heading',name='Value by acquisition source').wait_for();assert 'Instagram' in page.locator('table').inner_text();assert not errors,errors;browser.close();print('Browser smoke: registration, configuration, service, tracked link, mobile booking, status, analytics, responsive width and restart passed.')
 finally:
  server.terminate();server.wait(timeout=5)
