// No real requests. The public counter is outside this test environment.
'use strict';
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const js=fs.readFileSync(__dirname+'/../web/traffic.js','utf8');
function open(opts={}){
  const nodes={'#uvInfo':{hidden:true},'#pvInfo':{hidden:true},'#statsNote':{},'#visitors':{},'#views':{},
    '#localOpens':{},'#homeSnapshot':{textContent:JSON.stringify(opts.snapshot||null)}};
  const log=[],listeners={},storage=opts.storage||new Map(),window={};window.top=window.self=window;
  if(opts.frame)window.top={};
  const ctx={window,navigator:opts.nav||{},AbortController,setTimeout,clearTimeout,
    location:{origin:'https://bystreamzhang.github.io',pathname:'/citycue/',search:'?q=private',hash:'#me',...opts.loc},
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    document:{hidden:!!opts.hidden,prerendering:!!opts.pre,querySelector:id=>nodes[id],
      addEventListener:(key,fn)=>listeners[key]=fn},
    fetch:async(url,o)=>{
      log.push({url,...o});
      if(opts.down)throw Error('unavailable');
      return {ok:true,json:async()=>({success:true,data:opts.bad?{page_uv:'???',page_pv:-3}:
        {site_uv:999,site_pv:999,page_uv:17,page_pv:49}})};
    }};
  vm.runInNewContext(js,ctx);
  ctx.window.CityVisits.start();
  return {ctx,nodes,log,listeners,storage};
}
const flush=()=>new Promise(done=>setImmediate(done));
(async()=>{
  for(const cfg of [{nav:{globalPrivacyControl:true}},{nav:{doNotTrack:'1'}},{loc:{pathname:'/other/'}},
    {loc:{origin:'http://localhost:8000'}},{loc:{origin:'null'}},{frame:true},{loc:{pathname:'/citycue/metrics.html'}}]){
    assert.equal(open(cfg).log.length,0);
  }
  const tab=open({hidden:true,pre:true});
  assert.equal(tab.log.length,0);
  tab.ctx.document.hidden=false;
  await tab.listeners.visibilitychange();
  assert.equal(tab.log.length,0);
  tab.ctx.document.prerendering=false;
  await tab.listeners.prerenderingchange();await tab.listeners.visibilitychange();tab.ctx.window.CityVisits.start();
  assert.equal(tab.log.length,1);
  const [q]=tab.log;
  assert.equal(q.url,'https://busuanzi.9420.ltd/api');
  assert.equal(q.method,'POST');assert.equal(q.credentials,'omit');assert.equal(q.referrerPolicy,'no-referrer');
  assert.equal(q.headers['x-bsz-referer'],'https://bystreamzhang.github.io/citycue/');
  assert.deepEqual(Object.keys(q.headers),['x-bsz-referer']);assert.equal(q.body,undefined);
  assert.equal(tab.nodes['#views'].textContent,'49');assert.equal(tab.nodes['#visitors'].textContent,'17');
  assert.equal(tab.nodes['#localOpens'].hidden,true);
  tab.ctx.window.CityVisits.toggle();assert.equal(tab.storage.get('citycue.v1.skipVisits'),'yes');
  const opt=open({storage:tab.storage});assert.equal(opt.log.length,0);
  opt.ctx.window.CityVisits.toggle();assert.equal(opt.log.length,0);
  assert.equal(open({storage:opt.storage,loc:{pathname:'/citycue/index.html'}}).log.length,1);
  const bad=open({bad:true}),backup=open({down:true,snapshot:{uv:18,pv:40,at:'2026-12-22T15:00:00+08:00'}});
  await flush();
  assert.match(bad.nodes['#statsNote'].textContent,/暂不可用/);
  assert.equal(backup.nodes['#views'].textContent,'40');
  assert.equal(backup.log.length,1);assert.match(backup.nodes['#statsNote'].textContent,/快照/);
  console.log('Counter scope, privacy signals, deduplication and fallback passed.');
})().catch(e=>{console.error(e);process.exitCode=1});
