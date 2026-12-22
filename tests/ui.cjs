// Run "python build.py" first. Exercises the compiled scripts, not browser layout or permissions.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const read=file=>fs.readFileSync(path.resolve(__dirname,'../dist',file),'utf8');
const html=read('index.html');
const scriptTags=Array.from(html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g));
const catalog=JSON.parse(scriptTags.find(m=>m[1].includes('id="publicData"'))[2]);
const scripts=scriptTags.filter(m=>!m[1].includes('application/json')).map(m=>m[2]);
assert.equal(catalog.version,JSON.parse(read('version.json')).version);
assert.match(catalog.version,/^[a-f0-9]{16}$/);
assert.ok(catalog.cities.length && scripts.length);
assert.doesNotMatch(html,/<script[^>]+\bsrc=|\/\*CATALOG\*\/|<!--SCRIPTS-->/);
const markup=html.slice(html.indexOf('<body>'),html.indexOf('<script'));
const decode=s=>s.replaceAll('&lt;','<').replaceAll('&gt;','>').replaceAll('&quot;','"')
  .replaceAll('&#39;',"'").replaceAll('&amp;','&');
const event=(id,title,options={})=>({
  id,title,kind:'展览',start:'2026-12-19',end:'2027-01-30',place:'测试区展厅',district:'测试区',
  tags:['光谷','艺术'],url:'https://example.org/'+id,source:'本地夹具',note:'出行前核实场次。',
  price:0,checked:'2026-12-22',...options
});
// No assertions about volatile production records. Each simulated browser gets a fresh copy.
function fixture() {
  const events=[
    event('art','甲馆水墨展',{closed:[1]}),
    event('work','乙馆摄影展',{tags:['光谷','摄影']}),
    event('music','南岸音乐会',{kind:'演出',start:'2026-12-24T20:00',end:'',price:120,tags:['音乐','民谣']}),
    event('play','西城民谣之夜',{kind:'演出',start:'2026-12-25T20:00',end:'',price:60,tags:['音乐','民谣']}),
    event('job','校内招聘',{kind:'招聘',start:'2026-12-23T15:00',end:'',tags:[],price:null}),
    event('film','小剧场放映',{kind:'休闲',start:'2026-12-27T14:00',end:'',tags:['电影']}),
    event('old','已经结束的活动',{start:'2026-12-12',end:''}),
    ...Array.from({length:5},(_,i)=>event('walk'+i,'沿江散步'+i,{kind:'户外',tags:['徒步'],start:'2027-01-06',end:''}))
  ];
  return {version:'0011223344556677',cities:[
    {id:'wuhan',name:'武汉',updated:'2026-12-22',events},
    {id:'other',name:'乙城',updated:'2026-12-22',events:[event('music','乙城花展',{tags:['花卉']})]}
  ]};
}
const flush=()=>new Promise(done=>setImmediate(done));
function boot({db=new Map(),data=fixture(),online=false,production=false,blocked=false,full=false}={}) {
  const dom=new Map(),docListeners={},winListeners={},intervals=new Map();
  const get=id=>dom.get(id)||null;
  const calls={net:[],copied:[],sent:[],downloads:[],reloads:0};
  let time=Date.parse('2026-12-22T12:00:00+08:00'), version=data.version;
  const blobs=new Map(),dynamic=new Set();
  class Element {
    constructor(id='') {
      this.id=id;this.textContent='';this._html='';this.value='';this.dataset={};
      this.hidden=false;this.open=false;this.classList={toggle(){}};
    }
    set innerHTML(value) {
      this._html=value;
      if (this.id!=='modal') return;
      for (const id of dynamic) dom.delete(id);
      dynamic.clear();
      for (const m of value.matchAll(/<(select|textarea|input|p)\b[^>]*\bid="([^"]+)"[^>]*>/g)) {
        const [,kind,id]=m, el=new Element(id);
        dom.set(id,el);dynamic.add(id);
        const body=value.slice(m.index+m[0].length).split('</'+kind+'>')[0];
        if (kind==='textarea') el.value=decode(body);
        if (kind==='select') el.value=decode(body.match(/<option value="([^"]*)" selected>/)?.[1]||'');
        if (kind==='input') {
          el.value=decode(m[0].match(/value="([^"]*)"/)?.[1]||'');
          el.checked=m[0].includes('checked');
        }
      }
    }
    get innerHTML(){return this._html}
    showModal(){this.open=true}
    close(){this.open=false}
    setCustomValidity(s){this.error=s}
    reportValidity(){this.reported=true}
    focus(){this.focused=true}
    select(){this.selected=true}
    click(){calls.downloads.push({name:this.download,blob:blobs.get(this.href)})}
    remove(){}
  }
  for(const m of markup.matchAll(/<[a-z0-9]+\b[^>]*\bid="([^"]+)"[^>]*>/g)) {
    const el=new Element(m[1]);el.hidden=m[0].includes(' hidden');dom.set(el.id,el);
  }
  const payload=new Element('publicData');
  payload.textContent=JSON.stringify(data);
  dom.set(payload.id,payload);
  const document={hidden:false,body:{append(){}},querySelector:s=>get(s.slice(1)),
    querySelectorAll:s=>s==='[data-icon]'?Array.from(markup.matchAll(/data-icon="([^"]*)"/g),m=>({dataset:{icon:m[1]}})):[],
    addEventListener:(key,fn)=>docListeners[key]=fn,createElement:()=>new Element()};
  const navigator={clipboard:{writeText:async s=>calls.copied.push(s)}};
  const app=vm.createContext({
    document,navigator,Blob,AbortController,
    Date:class extends Date{static now(){return time}},
    setTimeout:()=>0,clearTimeout(){},setInterval:(fn,ms)=>intervals.set(ms,fn),
    addEventListener:(key,fn)=>winListeners[key]=fn,
    localStorage:{
      getItem(k){if(blocked) throw Error('unavailable');return db.get(k)??null},
      setItem(k,v){if(blocked||full) throw Error('unavailable');db.set(k,v)}
    },
    URL:{createObjectURL(blob){const u='blob:mock'+blobs.size;blobs.set(u,blob);return u},revokeObjectURL:u=>blobs.delete(u)},
    location:{protocol:online?'https:':'file:',reload:()=>calls.reloads++,
      ...(production?{origin:'https://bystreamzhang.github.io',pathname:'/citycue/'}:{})},
    fetch:async (url,options)=>{
      calls.net.push({url,...options});
      if(url==='https://busuanzi.9420.ltd/api'){
        return {ok:true,json:async()=>({success:true,data:{page_pv:35,page_uv:19,site_uv:820}})};
      }
      if(version===null) throw Error('offline');
      return {ok:true,json:async()=>({version})};
    },
    confirm:()=>true
  });
  app.window=app.self=app.top=app;
  for(const source of scripts) vm.runInContext(source,app,{timeout:5000});
  const act=async (act,value='')=>{
    const active=get('modal').open ? get('modal').innerHTML :
      [markup,'nav','filters','caption','rows','more'].map(k=>get(k)?.innerHTML||k).join('\n');
    const found=Array.from(active.matchAll(/<button\b[^>]*data-act="([^"]+)"[^>]*>/g)).find(m=>
      m[1]===act && decode(m[0].match(/data-value="([^"]*)"/)?.[1]||'')===String(value));
    assert.ok(found,'missing button '+act+' '+value);
    const btn=new Element();btn.dataset={act,value:String(value)};
    await docListeners.click({target:{closest:()=>btn}});
    await flush();
  };
  function search(q) {
    get('q').value=q;get('find').onsubmit({preventDefault(){}});
  }
  function change(id,value) {
    const target=get(id);target.value=String(value);
    docListeners.change({target});
  }
  return {get,act,change,search,db,calls,navigator,document,
    body:()=>get('rows').innerHTML,dialog:()=>get('modal').innerHTML,
    summary:()=>get('summary').value,
    sync:()=>winListeners.storage({key:'citycue.v1.user.wuhan'}),
    tick:stamp=>{time=Date.parse(stamp+'+08:00');docListeners.visibilitychange()},
    version:async v=>{version=v;await intervals.get(300000)()}};
}

let passed=0;
async function test(name,task){
  try {await task();passed++}
  catch(e){e.message=name+' · '+e.message.slice(0,240);throw e}
}
const searchArt='周末光谷有哪些免费展览';
const changeCity=async(page,id)=>{await page.act('city');await page.act('switch',id)};
const likeMusic=async(page)=>{page.search('南岸音乐会');await page.act('love','music')};
async function run() {
  await test('program mix follows city and batch without backfilling older records',async()=>{
    const report=read('metrics.html');
    const nodes=Object.fromEntries(Array.from(report.matchAll(/\bid="([\w-]+)"/g),m=>[m[1],{value:'',textContent:''}]));
    const city={name:'甲城',active:5,added:2,changed:0,removed:0};
    const base={id:'run',scope:'agent',status:'success',cities:{a:city,b:{...city,name:'乙城'}},totals:city,
      finished_at:'2026-12-22T08:00:00+08:00'};
    const first={before:{programs:2},after:{programs:4,free:1,weekend:2,topics:{演出:3,运动:1}}};
    const second={before:{programs:1},after:{programs:3,free:0,weekend:1,topics:{展览:3}}};
    nodes.runs.textContent=JSON.stringify([{...base,mix:{a:first,b:second}},base]);
    nodes.trafficData.textContent='[]';
    const script=report.match(/<script>([\s\S]*?)<\/script>/)[1];
    vm.runInNewContext(script,{document:{getElementById:key=>nodes[key]},window:{scrollTo(){}}});
    assert.match(nodes.mixRows.innerHTML,/甲城.*2 → 4 项.*运动 1.*乙城.*1 → 3 项/);
    nodes.scope.value='b';nodes.scope.onchange();
    assert.doesNotMatch(nodes.mixRows.innerHTML,/甲城/);
    assert.match(nodes.mixRows.innerHTML,/展览 3/);
    nodes.history.onclick({target:{dataset:{row:'1'}}});
    assert.equal(nodes.mix.hidden,true);
    assert.equal(nodes.mixRows.innerHTML,'');
  });
  await test('one public visit across interactions, privacy switch survives reopening',async()=>{
    const db=new Map(),opts={db,online:true,production:true};
    const page=boot(opts);await flush();
    assert.equal(page.get('visitors').textContent,'19');
    assert.equal(page.get('views').textContent,'35');
    assert.ok(page.get('localOpens').hidden);
    await page.act('all');await page.act('detail',0);await page.act('close');
    await page.act('map');await page.act('map');await changeCity(page,'other');
    page.search('乙城');await page.version('1100223344556677');
    await page.act('about');assert.match(page.dialog(),/关闭本机访问统计/);
    await page.act('visits');assert.match(page.dialog(),/允许本机参与统计/);
    assert.equal(page.calls.net.filter(r=>r.method==='POST').length,1);
    const off=boot(opts);await flush();assert.equal(off.calls.net.filter(r=>r.method==='POST').length,0);
    await off.act('about');await off.act('visits');
    assert.equal(boot(opts).calls.net.filter(r=>r.method==='POST').length,1);
  });
  await test('compiled public catalog starts without a network dependency',async()=>{
    const page=boot({data:catalog});
    assert.ok(page.get('headline').textContent.includes('去哪玩'));
    assert.ok(page.body());
    assert.equal(page.calls.net.length,0);
  });
  await test('everyone can browse the whole catalog and history',async()=>{
    const page=boot(),{act,get,body}=page;
    assert.match(get('head').innerHTML,/为你推荐.*10 项/);
    assert.doesNotMatch(body(),/校内招聘/);
    await act('all');
    assert.match(get('head').innerHTML,/全城活动.*11 项/);
    assert.equal((body().match(/<article>/g)||[]).length,9);
    await act('more');
    assert.equal((body().match(/<article>/g)||[]).length,11);
    await act('campus');assert.match(body(),/校内招聘/);
    await act('archive');assert.match(body(),/已经结束的活动/);
    await act('tag','电影');assert.match(body(),/小剧场放映/);
    await act('weekend');assert.match(body(),/小剧场放映/);
    await act('weekend');assert.match(body(),/小剧场放映/);
    await act('recent');assert.doesNotMatch(body(),/沿江散步/);
    await act('filter');get('budget').value='0';get('area').value='光谷';await act('apply');
    assert.match(get('head').innerHTML,/2 项/);assert.doesNotMatch(body(),/音乐会/);
  });
  await test('preferences persist, full catalog ignores them and reset restores defaults',async()=>{
    const {act,get,db,body}=boot();
    await act('prefs');await act('interest','艺术');
    get('area').value='光谷';get('budget').value='0';get('when').value='本周末';
    await act('save');
    assert.match(get('intro').textContent,/艺术/);assert.doesNotMatch(body(),/南岸音乐会/);
    const reload=boot({db});
    assert.match(reload.get('intro').textContent,/艺术/);assert.doesNotMatch(reload.body(),/南岸音乐会/);
    await reload.act('all');assert.match(reload.body(),/南岸音乐会/);
    await reload.act('prefs');assert.equal(reload.get('area').value,'光谷');
    assert.equal(reload.get('budget').value,'0');assert.equal(reload.get('when').value,'本周末');
    await reload.act('reset');assert.doesNotMatch(reload.get('intro').textContent,/艺术/);
  });
  await test('likes teach the local profile and undo is reversible',async()=>{
    const a=boot(),b=boot(),tab=boot({db:a.db});
    await likeMusic(a);
    await a.act('forYou');
    assert.ok(a.body().indexOf('西城民谣之夜')<a.body().indexOf('南岸音乐会'));
    assert.equal((a.body().match(/aria-pressed="true"/g)||[]).length,1);
    assert.doesNotMatch(a.body(),/喜欢过 · /);
    assert.match(a.body(),/兴趣相近/);
    await a.act('saved');assert.doesNotMatch(a.body(),/西城民谣之夜/);
    assert.match(a.get('head').innerHTML,/1 项/);
    await a.act('forYou');
    await a.act('prefs');assert.match(a.dialog(),/民谣 \+3/);await a.act('close');
    await b.act('saved');assert.match(b.get('head').innerHTML,/0 项/);
    tab.sync();await tab.act('saved');assert.match(tab.body(),/南岸音乐会/);
    await a.act('saved');await a.act('love','music');
    assert.match(a.get('head').innerHTML,/0 项/);
    await a.act('prefs');assert.doesNotMatch(a.dialog(),/民谣 \+3/);
  });
  await test('hide only in recommendations and restore',async()=>{
    const {act,search,body}=boot();
    search('南岸音乐会');await act('detail',0);await act('hide','music');
    assert.match(body(),/南岸音乐会/);
    await act('forYou');assert.doesNotMatch(body(),/南岸音乐会/);
    await act('prefs');await act('restore');assert.match(body(),/南岸音乐会/);
  });
  await test('same event ID is isolated by city, including local deletion',async()=>{
    const a=boot();await likeMusic(a);await changeCity(a,'other');await a.act('saved');
    assert.match(a.get('head').innerHTML,/0 项/);
    await a.act('all');assert.match(a.body(),/乙城花展/);await a.act('love','music');
    const b=boot({db:a.db});assert.match(b.get('headline').textContent,/乙城/);
    await b.act('prefs');await b.act('clear');await b.act('saved');
    assert.match(b.get('head').innerHTML,/0 项/);
    await changeCity(b,'wuhan');await b.act('saved');assert.match(b.body(),/南岸音乐会/);
  });
  await test('editable summaries, clipboard, system sharing and manual fallback',async()=>{
    const a=boot(),{act,get,calls,navigator,change}=a;
    await likeMusic(a);await act('forYou');await act('brief');
    assert.match(a.summary(),/可能喜欢/);
    await act('group','recent');assert.match(a.summary(),/近七天/);assert.doesNotMatch(a.summary(),/沿江散步/);
    change('amount',3);assert.match(a.summary(),/3 项/);
    await act('group','saved');assert.match(a.summary(),/南岸音乐会/);
    assert.doesNotMatch(a.summary(),/西城民谣|喜欢过|已喜欢/);
    assert.match(a.summary(),/https:\/\/example.org\/music/);
    assert.equal(calls.copied.length,0);
    get('summary').value='只发送我修改过的清单';
    await act('copy');assert.equal(calls.copied[0],'只发送我修改过的清单');
    await act('share');assert.equal(calls.copied.length,2);assert.match(get('result').textContent,/已复制/);
    navigator.share=async info=>calls.sent.push(info);
    await act('share');assert.equal(calls.sent[0].text,'只发送我修改过的清单');
    navigator.share=async()=>{throw Object.assign(Error('cancel'),{name:'AbortError'})};
    await act('share');assert.equal(calls.copied.length,2);assert.ok(!get('summary').selected);
    delete navigator.share;delete navigator.clipboard;
    await act('copy');assert.ok(get('summary').selected);assert.match(get('result').textContent,/选中文字/);
    await act('txt');assert.equal(calls.downloads[0].name,'CityCue-wuhan.txt');
    assert.equal(await calls.downloads[0].blob.text(),'只发送我修改过的清单');
    get('summary').value='  ';await act('copy');assert.match(get('result').textContent,/请先输入/);
    assert.equal(calls.net.length,0);
  });
  await test('single activity and matching query summaries, calendar closures',async()=>{
    const a=boot(),{act,get,calls}=a;
    a.search(searchArt);await act('brief');assert.match(a.summary(),/当前结果（2 项）/);await act('close');
    await act('detail',0);assert.match(a.dialog(),/常规闭馆日为周二/);
    a.change('visit','2026-12-29');await act('calendar',0);
    assert.equal(calls.downloads.length,0);assert.ok(get('visit').reported);
    a.change('visit','2026-12-26');assert.equal(get('visit').error,'');await act('calendar',0);
    assert.match(await calls.downloads[0].blob.text(),/DTSTART;VALUE=DATE:20261226/);
    await act('one',0);assert.match(a.summary(),/单项活动（1 项）/);
    await act('close');await likeMusic(a);await act('saved');await act('calendar');
    assert.equal(calls.downloads[1].name,'CityCue-wuhan.ics');
    assert.match(await calls.downloads[1].blob.text(),/DTSTART:20261224T120000Z/);
  });
  await test('escaped public titles and free text cannot add HTML controls',async()=>{
    const data=fixture();data.cities[0].events[0].title='<mark>测试</mark>';
    const a=boot({data});a.search(searchArt);
    assert.match(a.body(),/&lt;mark&gt;/);assert.doesNotMatch(a.body(),/<mark>/);
    a.search('<按钮>');assert.match(a.get('caption').innerHTML,/&lt;按钮&gt;/);
  });
  await test('automatic requests only check same-origin version metadata',async()=>{
    const a=boot({online:true});await flush();
    assert.equal(a.calls.net.length,1);
    assert.deepEqual(a.calls.net[0],{url:'./version.json',cache:'no-store',mode:'same-origin',credentials:'omit',redirect:'error'});
    assert.ok(a.get('fresh').hidden);
    await a.version(null);await a.version('bad-value');assert.ok(a.get('fresh').hidden);
    a.document.hidden=true;await a.version('1100223344556677');assert.ok(a.get('fresh').hidden);
    a.document.hidden=false;await a.version('1100223344556677');assert.equal(a.get('fresh').hidden,false);
    await a.act('refresh');assert.equal(a.calls.reloads,1);
    const b=boot();b.search('南岸音乐会');assert.match(b.body(),/南岸音乐会/);
    b.tick('2026-12-24T20:01');assert.doesNotMatch(b.body(),/南岸音乐会/);
  });

  await test('blocked storage retains memory until the page closes',async()=>{
    for(const options of [{blocked:true},{full:true}]) {
      const a=boot(options);await likeMusic(a);assert.equal(a.get('mem').hidden,false);
      await changeCity(a,'other');await changeCity(a,'wuhan');
      await a.act('saved');assert.match(a.body(),/南岸音乐会/);
      const b=boot({...options,db:a.db});await b.act('saved');assert.doesNotMatch(b.body(),/南岸音乐会/);
    }
  });
  await test('subscribe without a flood, detect updates, deduplicate changes, remove',async()=>{
    const a=boot();await likeMusic(a);
    a.search(searchArt);await a.act('watch');assert.equal(a.get('sub').textContent,'取消关注');
    assert.doesNotMatch(a.get('updates').className,/dot/);await a.act('updates');
    assert.doesNotMatch(a.dialog(),/搜索有新结果/);await a.act('replay',searchArt);
    assert.match(a.get('head').innerHTML,/2 项/);
    const data=fixture(),events=data.cities[0].events;
    events.push(event('new','新开展览'));
    events.find(e=>e.id==='music').place='通知更新后的会场';
    const b=boot({db:a.db,data});assert.match(b.get('updates').className,/dot/);
    await b.act('updates');assert.match(b.dialog(),/搜索有新结果 · 新开展览/);
    assert.match(b.dialog(),/资料有变动 · 南岸音乐会/);
    assert.doesNotMatch(b.get('updates').className,/dot/);
    const reload=boot({db:a.db,data});assert.doesNotMatch(reload.get('updates').className,/dot/);
    await reload.act('updates');
    assert.equal((reload.dialog().match(/搜索有新结果/g)||[]).length,1);
    await reload.act('remove',searchArt);assert.doesNotMatch(reload.dialog(),/取消关注/);
    events.splice(events.findIndex(e=>e.id==='music'),1);
    const removed=boot({db:a.db,data});await removed.act('updates');
    assert.match(removed.dialog(),/已移出目录，请核实 · 南岸音乐会/);
  });
  await test('local visits count page opens only, never change cities or interact with the network',async()=>{
    const a=boot();assert.equal(a.get('localOpens').textContent,'本机访问 1 次');
    await changeCity(a,'other');
    assert.equal(a.get('listed').textContent,'1 条公开记录');
    assert.equal(a.get('localOpens').textContent,'本机访问 1 次');
    assert.equal(a.calls.net.length,0);
    const b=boot({db:a.db});
    assert.equal(b.get('localOpens').textContent,'本机访问 2 次');
    assert.equal(boot({blocked:true}).get('localOpens').textContent,'');
  });
  await test('map switch, article, credited image and review period',async()=>{
    const data=fixture(),e=data.cities[0].events[0];
    e.geo={label:'示例馆',lat:30.59,lon:114.33,precision:'area',source:e.url};
    e.poster={source:e.url,url:'https://example.org/a.jpg',credit:'示例馆'};
    e.reviews=[{platform:'观众访谈',url:e.url,date:'2025-05-01',period:'previous',summary:'示例回顾'}];
    const a=boot({data});
    a.search('甲馆');await a.act('map');assert.match(a.body(),/id="mapbox"/);
    assert.match(a.body(),/活动示意图/);assert.match(a.body(),/id="zcore"/);
    assert.ok(a.body().indexOf('id="zin"')<a.body().indexOf('id="mapbox"'));
    await a.act('map');assert.match(a.body(),/a.jpg/);
    await a.act('detail',0);
    assert.match(a.dialog(),/往届活动/);assert.match(a.dialog(),/大致区域/);
    assert.match(a.dialog(),/观众访谈/);
  });
  console.log('CityCue simulated UI passed '+passed+' checks.');
}
run().catch(e=>{console.error(e.message.slice(0,350));console.error(e.stack.split('\n').filter(line=>/at /.test(line)).slice(0,6).join('\n'));process.exitCode=1});
