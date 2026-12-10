// Actual application JS in Node, with a small DOM stub and controlled API latency.
// This is not a full browser rendering test.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
const boot=src.lastIndexOf('(async()=>{try{const [_,kind,key]');assert(boot>0);
const elements={app:{innerHTML:''},modal:{open:false,addEventListener(){},close(){}},toast:{textContent:''},'data-sync':{textContent:''},'customer-results':{innerHTML:''},'customer-search':{value:''},'customer-filter':{value:'all'}};
const profile={id:1,business:'Studio',professional:'Jane',email:'jane@example.test',slug:'studio',zone:'Europe/Riga',currency:'EUR',locale:'en-GB',hours:Object.fromEntries(Array.from({length:7},(_,i)=>[i,[['09:00','17:00']]])),notice:0,deposit_mode:'none',deposit_amount:0,policy:'Policy',contact:''};
const baseAp={id:1,customer_id:1,customer_name:'Client',customer_email:'client@example.test',customer_phone:'',service:1,service_name:'Cut',start:Date.parse('2026-12-09T22:30:00Z')/1000,end:Date.parse('2026-12-09T23:00:00Z')/1000,price:4000,currency:'EUR',status:'completed',source:'Instagram',attribution:'link',deposit:0,payment_status:'not_required',test_paid:0,paid:3000};
let fixture={profile,services:[{id:1,name:'Cut',active:1,price:4000,duration:30,buffer:0,description:''}],appointments:[baseAp,{...baseAp,id:2,status:'cancelled',source:'Unknown',attribution:'unknown',paid:0},{...baseAp,id:3,start:Date.parse('2026-12-10T22:30:00Z')/1000,source:'Outside range'}],customers:[{id:1,name:'Client',email:'client@example.test',phone:'',visits:1,cancellations:1,no_shows:0}],sources:[],blocks:[]};
let requests=0,delayed=false,pending=[];
const context=vm.createContext({console,assert,Date,Intl,URLSearchParams,setTimeout:()=>0,clearTimeout(){},confirm:()=>true,window:{addEventListener(){}},location:{hash:'',origin:'https://velora.test',pathname:'/'},document:{activeElement:null,visibilityState:'visible',querySelector(sel){if(sel==='[name=customer-filter]')return elements['customer-filter'];return elements[sel.slice(1)]||null;},addEventListener(){}},fetch:async(url)=>{assert.equal(url,'/api/dashboard');requests++;const data=structuredClone(fixture);if(delayed)await new Promise(resolve=>pending.push(resolve));return{ok:true,json:async()=>data};},getRequests:()=>requests,delay:v=>{delayed=v;},resolveNext:()=>pending.shift()(),resolveLast:()=>pending.pop()(),setFixture:v=>{fixture=v;},getFixture:()=>structuredClone(fixture),html:()=>elements.app.innerHTML});
vm.runInContext(src.slice(0,boot),context);
(async()=>{
 await vm.runInContext(`(async()=>{
  await loadData();assert.equal(getRequests(),1);assert.equal(me.id,1);
  for(const p of ['overview','calendar','services','customers','sources','analytics','settings'])await enter(p);
  assert.equal(getRequests(),1,'cached navigation must not fetch');assert.match(html(),/Working hours/);
  rangeFrom='2026-12-10';rangeTo='2026-12-10';let stats=localAnalytics();assert.equal(stats.total,2);assert.equal(stats.completed,4000);assert.equal(stats.paid,3000);assert.equal(stats.estimated,4000);assert.equal(stats.counts.cancelled,1);assert.equal(stats.sources.length,2);
  snapshotAt-=31000;delay(true);await enter('services');assert.match(html(),/Build a menu/);assert.equal(getRequests(),2);assert.ok(snapshotPromise,'stale refresh is in flight after navigation returned');
  await enter('calendar');assert.match(html(),/All appointments/);assert.equal(getRequests(),2,'one in-flight refresh only');resolveNext();await snapshotPromise;
  const old=loadData(true);let data=getFixture();data.services[0].name='Updated';setFixture(data);const fresh=loadData(true);resolveLast();await fresh;assert.equal(services[0].name,'Updated');resolveNext();await old;assert.equal(services[0].name,'Updated','out-of-order result ignored');
  const late=loadData(true);clearWorkspace();resolveNext();await late;assert.equal(me,null);assert.equal(services.length,0);assert.equal(customers.length,0);assert.equal(snapshotAt,0);
 })()`,context);
 console.log('Frontend checks passed: 7 cached sections, timezone analytics, non-blocking refresh, deduplication, out-of-order safety and logout isolation.');
})().catch(e=>{console.error(e);process.exitCode=1;});
