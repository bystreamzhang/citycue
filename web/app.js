// CityCue runs entirely in the browser. No sign-in, user API or model calls.
(() => {
'use strict';
const data=JSON.parse($('#publicData').textContent);
const titles={forYou:'为你推荐',all:'全城活动',recent:'近七天',campus:'校园资讯',saved:'我的喜欢',archive:'往期活动'};
const days=['不限','今天','本周末','近七天','晚上'], budgets=[-1,0,30,50,100,150,300];
const money=b=>b<0?'不限':b===0?'只看免费':b+' 元以内';
const empty=()=>({interests:[],stars:[],hidden:[],watches:[],area:'不限',budget:-1,when:'不限',campus:false,logs:[],seen:{},unread:0});
const now=()=>new Date(Date.now()+8*3600000).toISOString().slice(0,16);
const modal=$('#modal'), prefix='citycue.v1.';
const blank=()=>({mode:'forYou',q:'',tag:'',when:'不限',area:'不限',budget:-1});
let mapOn=false,releaseMap=null;
let c,p,E,areas,topics,clock,items,filters=blank(),limit=9,timer,draft,shareType,shareCount,sourceRows;
const storage=new Map(),unsaved=new Set();
function read(k){
  if(unsaved.has(k))return storage.get(k);
  try{return JSON.parse(localStorage.getItem(prefix+k))}catch{$('#mem').hidden=false;return storage.get(k)}
}
function write(k,v){
  storage.set(k,v);
  try{localStorage.setItem(prefix+k,JSON.stringify(v));unsaved.delete(k)}
  catch{unsaved.add(k);$('#mem').hidden=false}
}
function save(){ write('user.'+c.id,p) }
function toggle(a,v){return a.includes(v)?a.filter(t=>t!==v):[...a,v]}
function toast(msg){
  clearTimeout(timer);$('#toast').textContent=msg;$('#toast').hidden=false;
  timer=setTimeout(()=>$('#toast').hidden=true,3500);
}
function profile(){
  const d=read('user.'+c.id)||{}, o=empty();
  for(const k of ['interests','stars','hidden','watches','logs']){
    if(Array.isArray(d[k]))o[k]=[...new Set(d[k].filter(x=>typeof x==='string'))];
  }
  if(d.seen && typeof d.seen==='object')o.seen=d.seen;
  if(Number.isInteger(d.unread))o.unread=d.unread;
  if(areas.includes(d.area))o.area=d.area;
  if(days.includes(d.when))o.when=d.when;
  if(budgets.includes(d.budget))o.budget=d.budget;
  o.campus=d.campus===true;
  return o;
}
function observe(initialQuery=null){
  const seen={},newLogs=[];
  function track(key,row,initial=false){
    const sig=JSON.stringify([row.title,row.start,row.end,row.place,E.price(row),row.warning,row.note,row.closed]);
    seen[key]=sig;
    if(p.seen[key] && p.seen[key]!==sig)newLogs.push('资料有变动 · '+row.title);
    else if(!initial&&!p.seen[key] && key.startsWith('watch:'))newLogs.push('搜索有新结果 · '+row.title);
  }
  for(const id of p.stars){
    const e=c.events.find(x=>x.id===id);
    if(e)track('star:'+id,e);
    else if(p.seen['star:'+id]){
      try{newLogs.push('已移出目录，请核实 · '+JSON.parse(p.seen['star:'+id])[0])}catch{}
    }
  }
  for(const q of p.watches)for(const row of E.list(p,{mode:'all',q}))track('watch:'+JSON.stringify([q,row.id]),row,q===initialQuery);
  p.seen=seen;
  const news=[...new Set(newLogs)].map(t=>clock.slice(0,10)+'  '+t);
  p.logs=[...news,...p.logs].slice(0,40);p.unread=Math.min(40,p.unread+news.length);
  save();
}
function openCity(id){
  c=data.cities.find(city=>city.id===id)||data.cities.find(city=>city.id==='wuhan')||data.cities[0];
  clock=now();E=window.CityEngine.create(c,clock);
  topics=[...new Set(c.events.flatMap(E.tags))];
  areas=[...new Set(['不限',...(topics.includes('光谷')?['光谷']:[]),...c.events.map(e=>e.district).filter(Boolean)])];
  p=profile();write('city',c.id);
  $('#city').innerHTML=ic('pin',16)+esc(c.name);
  $('#hero').className=c.id;
  if(location.protocol==='file:')$('#report').href='https://bystreamzhang.github.io/citycue/metrics.html';
  $('#headline').textContent='今天，'+c.name+'去哪玩？';
  $('#q').placeholder=c.id==='wuhan'?'周末光谷免费展览':'搜活动、场地或时间';
  $('#edition').textContent=c.name+'站 · 资料更新于 '+c.updated;
  $('#listed').textContent=c.events.length+' 条公开记录';
  observe();go('forYou');
}
function go(mode,extra={}){
  filters={...blank(),mode,...extra};$('#q').value=filters.q;limit=9;render();
}
function btn(act,title,cl='',value='',on=false){
  return '<button data-act="'+act+'" class="'+cl+(on?' on':'')+'" data-value="'+esc(value)+'">'+title+'</button>';
}
function select(id,opts,val,fn=x=>x){
  return '<select id="'+id+'">'+opts.map(x=>'<option value="'+esc(x)+'"'+(x===val?' selected':'')+'>'+esc(fn(x))+'</option>').join('')+'</select>';
}
function dialog(title,content){
  modal.innerHTML='<div class="modalHeader"><h2 id="modalTitle">'+esc(title)+'</h2><button class="round" data-act="close" aria-label="关闭">'+ic('close')+'</button></div><div class="inside">'+content+'</div>';
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
}
function picture(e){
  const base=art(e);
  if(!e.poster)return base;
  const url=e.poster.local && location.protocol!=='file:'?esc(e.poster.local):safe(e.poster.url);
  return '<div class="promo">'+base+'<img alt="'+esc(e.title)+' · 宣传图" src="'+url+'" loading="lazy" decoding="async" referrerpolicy="no-referrer" data-photo="'+safe(e.poster.url)+'"></div>';
}
document.addEventListener('error',ev=>{
  const img=ev.target;
  if(!img?.dataset?.photo)return;
  if(img.getAttribute('src')!==img.dataset.photo){img.src=img.dataset.photo;return}
  img.remove();
},true);
function comments(e){
  if(!e.reviews?.length)return '';
  return '<section class="reviews"><h3>现场口碑 <small>公开体验摘编</small></h3>'+
    e.reviews.map(r=>'<div><p>'+esc(r.summary)+'</p><span>'+({current:'本期活动',previous:'往届活动',venue:'场馆体验'}[r.period])+
    ' · '+esc(r.date)+' · <a target="_blank" rel="noopener noreferrer" href="'+safe(r.url)+'">'+esc(r.platform)+' 原文</a></span></div>').join('')+'</section>';
}
function card(e,i){
  const yes=p.stars.includes(e.id), msg=yes?'已喜欢':e.conflicts.length?'与喜欢的场次冲突':e.why.find(reason=>reason!==E.price(e));
  const label=E.tags(e).includes('电影')?'电影':e.kind;
  return '<article><div class="pic">'+picture(e)+'<span class="badge">'+esc(label)+'</span>'+
    '<button class="love'+(yes?' yes':'')+'" data-act="love" data-value="'+esc(e.id)+'" aria-pressed="'+yes+'" aria-label="'+(yes?'取消喜欢':'喜欢')+' '+esc(e.title)+'">'+ic('heart',21)+'</button></div>'+
    '<div class="card"><h3>'+btn('detail',esc(e.title),'title',i)+'</h3>'+
    '<div class="line">'+ic('time',16)+'<span>'+esc(e.expired?'已结束 · '+E.date(e):E.date(e))+'</span></div>'+
    '<div class="line">'+ic('pin',16)+'<span>'+esc(e.place)+'</span></div>'+
    '<div class="tail"><strong>'+esc(E.price(e))+'</strong><span class="'+(e.conflicts.length?'warn':'')+'">'+esc(msg||e.district||e.source)+'</span></div></div></article>';
}
function render(){
  const mode=filters.mode,personal=mode==='forYou',query=filters.q, saved=p.stars.filter(id=>c.events.some(e=>e.id===id)).length;
  $('#day').textContent=clock.slice(5,7)+' 月 '+clock.slice(8,10)+' 日  ·  星期'+'日一二三四五六'[new Date(clock.slice(0,10)).getUTCDay()]+'  /  '+c.name+'生活指南';
  $('#intro').textContent=p.interests.length?'你关注的 '+p.interests.slice(0,4).join('、')+' ':
    saved?'已喜欢 '+saved+' 项':'发现身边的新去处';
  $('#nav').innerHTML=['forYou','all','saved'].map((m,i)=>btn(m,['发现','全城','喜欢'+(saved?' '+saved:'')][i],'navlink','',m===mode||m==='all'&&['recent','campus','archive'].includes(mode))).join('');
  $('#updates').className='round'+(p.unread?' dot':'');
  $('#filters').innerHTML='<div class="chips scroll">'+btn('forYou','推荐','chip','',personal&&!filters.tag)+
    btn('recent','近七天','chip','',mode==='recent')+
    btn('weekend','本周末','chip','',filters.when==='本周末')+
    ['免费','展览','演出','电影','市集','户外','运动','阅读','手作','脱口秀','夜游','美食','亲子'].filter(t=>topics.includes(t)).map(t=>btn('tag',t,'chip',t,filters.tag===t)).join('')+
    (topics.includes('校园')?btn('campus','校园','chip','',mode==='campus'):'')+
    btn('archive','往期','chip','',mode==='archive')+'</div>'+btn('filter',ic('tune',16)+'筛选','filter','',filters.area!=='不限'||filters.when!=='不限'||filters.budget>=0);
  items=E.list(p,filters);
  $('#head').innerHTML=esc(query?'搜索结果':filters.tag||titles[mode])+'<small>'+items.length+' 项</small>';
  $('#sub').hidden=!query;$('#sub').textContent=p.watches.includes(query)?'取消关注':'关注搜索';
  const bits=[query?'“'+query+'”':'',filters.when!=='不限'?filters.when:'',filters.area!=='不限'?filters.area:'',filters.budget>=0?money(filters.budget):''].filter(Boolean);
  $('#caption').innerHTML=bits.length?esc(bits.join(' · '))+btn('all','清除筛选','link'):
    personal?btn('prefs',ic('spark',16)+(p.interests.length||saved?'查看推荐依据':'选兴趣标签'),'link') :
    mode==='saved'?btn('calendar','导出喜欢的日程','link'):'';
  if(releaseMap){releaseMap();releaseMap=null}
  $('#layout').innerHTML=mapOn?ic('list',19)+'列表':
    '<svg width="24" height="24" viewBox="0 0 26 26" aria-hidden="true" stroke-linejoin="round">'+
    '<path d="M2 8 9 5l8 3 7-3v15l-7 3-8-3-7 3Z" fill="#fffdf4" stroke="#116753" stroke-width="1.7"/>'+
    '<path d="M9 5v15l8 3V8Z" fill="#93d5b6"/><path d="m3 16 6-4 8 5 6-4" fill="none" stroke="#3a998b" stroke-width="1.4"/>'+
    '<path d="M16 15S10.5 9.7 10.5 6a5.5 5.5 0 1 1 11 0c0 3.7-5.5 9-5.5 9Z" fill="#df5f26" stroke="#fff" stroke-width="1.1"/>'+
    '<circle cx="16" cy="6" r="2" fill="white"/></svg>地图';
  $('#layout').setAttribute?.('aria-pressed',String(mapOn));
  $('#rows').className=mapOn?'mapview':'';
  $('#more').hidden=mapOn;
  if(mapOn&&items.length){releaseMap=window.CityMap.mount($('#rows'),items,detail,c);return}
  $('#rows').innerHTML=items.length?items.slice(0,limit).map(card).join(''):
    '<div class="empty"><h3>'+(mode==='saved'?'还没有符合条件的喜欢记录':'没有符合条件的活动')+'</h3><p>可以换个关键词，或查看全城和往期活动。</p>'+btn('all','看全城','pale')+' '+btn('archive','看往期','pale')+'</div>';
  $('#more').innerHTML=items.length>limit?btn('more','查看更多 · 还有 '+(items.length-limit)+' 项','pale'):'';
}
function detail(i){
  const e=items[i], yes=p.stars.includes(e.id), closed=e.closed?.map(n=>'周'+'一二三四五六日'[n]).join('、');
  const ext=(url,label)=>'<a href="'+safe(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+'</a>';
  const flexible=e.daily||e.permanent||e.end&&e.start.length===10;
  dialog(e.title,picture(e)+'<div class="chips labels">'+E.tags(e).slice(0,8).map(t=>'<span>'+esc(t)+'</span>').join('')+'</div>'+
    '<p>'+esc(E.date(e))+' · <b>'+esc(E.price(e))+'</b></p><p>'+esc(e.place)+'</p>'+
    (closed?'<p>常规闭馆日为'+esc(closed)+'</p>':'')+
    (e.expired?'<p class="warn">活动已结束</p>':flexible?'<p>建议到访日 <input aria-label="到访日" type="date" id="visit" min="'+clock.slice(0,10)+'" value="'+e.suggested+'" '+(e.end&&!e.permanent?'max="'+e.end.slice(0,10)+'"':'')+'></p>':'')+
    '<p>'+esc(e.note)+'</p>'+(e.warning?'<p class="warn">'+esc(e.warning)+'</p>':'')+
    (e.conflicts.length?'<p class="warn">时间冲突 · '+esc(e.conflicts.join('、'))+'</p>':'')+
    (e.why.length?'<p class="softText">推荐依据 · '+esc(e.why.join(' / '))+'</p>':'')+
    comments(e)+
    (e.geo?'<p class="sub">'+ext(e.geo.source,e.geo.precision==='area'?'大致区域':'地点依据')+' · '+esc(e.geo.label)+'</p>':'')+
    (e.poster?'<p class="sub">图源 '+ext(e.poster.source,e.poster.credit)+'</p>':'')+
    '<p class="sub">来源 '+ext(e.url,e.source)+(e.extra?' · '+ext(e.extra,'补充信息'):'')+' · '+esc(e.checked)+' 核对</p>'+
    '<div class="bar">'+btn('love',ic('heart')+(yes?'取消喜欢':'喜欢'),'primary',e.id)+
    (!e.expired?btn('calendar','存日历','pale',i)+btn('one','生成清单','pale',i):'')+
    btn('hide',p.hidden.includes(e.id)?'恢复推荐':'减少推荐','text',e.id)+'</div>');
}
function options(o){
  return '<div class="fields"><label>单人票价'+select('budget',budgets,o.budget,money)+'</label><label>时间'+select('when',days,o.when)+'</label><label>区域'+select('area',areas,o.area)+'</label></div>';
}
function opts(){return {budget:Number($('#budget').value),area:$('#area').value,when:$('#when').value}}
function prefs(){
  draft={...p,interests:[...p.interests]};
  const learned=Object.entries(E.weights(p)).sort((a,b)=>b[1]-a[1]);
  const first=['展览','摄影','电影','美食','演出','户外','运动','阅读','手作','脱口秀','市集','夜游','音乐','艺术','动漫','亲子','讲座','比赛','招聘'];
  const popular=[...new Set([...p.interests,...first.filter(t=>topics.includes(t))])];
  const chips=a=>a.map(t=>btn('interest',esc(t),'chip',t,draft.interests.includes(t))).join('');
  dialog('我的偏好','<p class="sub">兴趣影响排序，时间和预算用于筛选。</p>'+
    '<h3>感兴趣的标签</h3><div class="chips">'+chips(popular)+'</div><details><summary>更多标签</summary><div class="chips">'+chips(topics.filter(t=>!popular.includes(t)))+'</div></details>'+
    options(p)+'<label class="switch"><input id="campus" type="checkbox" '+(p.campus?'checked':'')+'> 在推荐中加入校园活动</label>'+
    '<h3>从喜欢中学到的标签</h3><p class="sub">仅影响排序，不会自动点赞。</p>'+
    '<div class="chips labels">'+(learned.length?learned.map(([t,w])=>'<span>'+esc(t)+' +'+w+'</span>').join(''):'还没有记录')+'</div>'+
    '<div class="bar">'+btn('save','更新推荐','primary')+btn('reset','重置偏好','pale')+'</div>'+
    '<div class="bar">'+btn('restore','恢复隐藏的 '+p.hidden.length+' 项','link')+btn('clear','清除本城个人数据','text danger')+'</div>');
}
function updates(){
  dialog('订阅与动态','<p class="sub">下次打开时查看变动。</p><h3>已关注的搜索</h3>'+
    (p.watches.map(q=>'<div class="watch">'+btn('replay',esc(q),'link',q)+btn('remove','取消关注','text',q)+'</div>').join('')||'<p>先搜全城，再点「关注搜索」。</p>')+
    '<h3>最近动态</h3>'+(p.logs.map(t=>'<p class="sub">'+esc(t)+'</p>').join('')||'<p>暂时没有新动态。</p>'));
  p.unread=0;save();render();
}
const groups={recent:'近七天',forYou:'可能喜欢',saved:'我的喜欢',current:'当前结果',one:'单项活动'};
function brief(type,count=5){
  shareType=type;shareCount=count;
  const results=type==='one'?sourceRows:type==='current'?items:E.list(p,{mode:type});
  const rows=results.filter(e=>!e.expired).slice(0,count);
  const text=E.brief(rows,groups[type]);
  dialog('生成活动清单','<p class="sub">复制到豆包或 DeepSeek，继续规划行程。</p>'+
    '<div class="chips">'+Object.keys(groups).filter(t=>t!=='one'||sourceRows?.length).map(t=>btn('group',groups[t],'chip',t,t===type)).join('')+'</div>'+
    '<div class="bar compact"><label>最多 '+select('amount',[3,5,10,20],count)+' 项</label><span class="sub">已选 '+rows.length+' 项 · 排除已结束活动</span></div>'+
    (text?'<textarea spellcheck="false" id="summary" aria-label="可编辑清单">'+esc(text)+'</textarea>'+
    '<div class="bar">'+btn('copy',ic('copy')+'复制清单','primary')+btn('share',ic('share')+'系统分享','pale')+btn('txt','下载 TXT','pale')+'</div><p class="sub" id="result" role="status">分享前可编辑。</p>':
    '<p class="notice">暂无可分享的活动，请换一种清单。</p>'));
}
async function transfer(act){
  const field=$('#summary'), info=$('#result'), text=field.value.trim();
  if(!text){info.textContent='请先输入要分享的文字。';return}
  if(act==='txt')return download('CityCue-'+c.id+'.txt','text/plain;charset=utf-8','\uFEFF'+text);
  try{
    if(act==='share'&&navigator.share){await navigator.share({title:'城里见 · '+c.name,text});return}
    await navigator.clipboard.writeText(text);
    info.textContent=(act==='share'?'设备未提供系统分享，已复制。':'已复制。')+'打开豆包或 DeepSeek，新建对话并粘贴即可。';
  }catch(err){
    if(err?.name==='AbortError')return;
    field.focus();field.select();info.textContent='已选中文字。请按 Ctrl+C、⌘C 或长按复制。';
  }
}
function download(name,type,text){
  if(!text)return;
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([text],{type}));a.download=name;
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}
function calendar(index){
  let rows=index===''?E.list(p,{mode:'saved'}):[items[Number(index)]];
  if(index!==''&&$('#visit')){
    const day=$('#visit').value;
    if(!day||!E.list(p,{mode:'all',when:day}).some(x=>x.id===rows[0].id)){
      $('#visit').setCustomValidity('请选开放日期，避开闭馆日和已过时段。');$('#visit').reportValidity();return;
    }
    rows=[{...rows[0],suggested:day}];
  }
  const text=E.ics(rows);
  if(!text)return toast('没有仍可参加的活动。');
  download('CityCue-'+c.id+'.ics','text/calendar;charset=utf-8',text);
}
function about(){
  const src=[...new Set(c.events.map(e=>e.source))];
  dialog('数据来源与隐私','<p>'+esc(c.name)+' · '+c.events.length+' 条公开记录 · '+esc(c.updated)+' 更新</p>'+
    '<p>'+esc(src.join('、'))+'</p><p>维护者在后台整理公开资料。点击活动详情可查看原文与核对日期。门票、余位和临时调整以主办方为准。</p>'+
    '<p>按北京时间筛选。地图是内置示意图，部分宣传图来自原站。</p>'+
    '<p>偏好、点赞、订阅和本机访问次数只存在本机。'+esc($('#localOpens').textContent)+'</p>'+
    '<p>正式首页用 <a href="https://busuanzi.9420.ltd/" target="_blank" rel="noopener noreferrer">不蒜子</a> 汇总两城访问量。服务会收到固定的首页网址、IP 和浏览器信息，用于估算访客。不会发送搜索词、偏好或收藏。</p>'+
    window.CityVisits.setting()+
    '<p>在「我的偏好」中可以按城市清除记录。无痕模式或禁用存储时，关闭页面可能会丢失记录。</p>'+
    '<p><a rel="noopener noreferrer" target="_blank" href="https://github.com/bystreamzhang/citycue">项目源码与更新记录</a></p>');
}
$('#find').onsubmit=ev=>{
  ev.preventDefault();go('all',{q:$('#q').value.trim()});
};
document.addEventListener('change',ev=>{
  if(ev.target.id==='amount')brief(shareType,+ev.target.value);
  if(ev.target.id==='visit')ev.target.setCustomValidity('');
});
document.addEventListener('click',async ev=>{
  const b=ev.target.closest('[data-act]');if(!b)return;
  const a=b.dataset.act, v=b.dataset.value||'', close=()=>{if(modal.open)modal.close()};
  if(Object.hasOwn(titles,a)){close();return go(a)}
  switch(a){
    case 'map':mapOn=!mapOn;return render();
    case 'refresh':location.reload();return;
    case 'close':close();return;
    case 'about':return about();
    case 'visits':{
      const ok=window.CityVisits.toggle();
      about();
      return toast(ok?'已保存，下次打开首页生效':'浏览器未保存设置');
    }
    case 'city':return dialog('选择城市','<p class="sub">各城偏好独立保存。</p><div class="chips">'+data.cities.map(x=>btn('switch',esc(x.name),'chip',x.id,c.id===x.id)).join('')+'</div>');
    case 'switch':close();return openCity(v);
    case 'tag':return go('all',{tag:filters.tag===v?'':v});
    case 'weekend':return go('all',{q:filters.q,tag:filters.tag,area:filters.area,budget:filters.budget,
      when:filters.when==='本周末'?'不限':'本周末'});
    case 'detail':return detail(+v);
    case 'more':limit+=9;return render();
    case 'love':{
      const like=!p.stars.includes(v);
      p.stars=toggle(p.stars,v);if(like)p.hidden=p.hidden.filter(id=>id!==v);
      close();observe();render();return toast(like?'已加入喜欢':'已取消喜欢');
    }
    case 'hide':p.hidden=toggle(p.hidden,v);close();save();render();return toast('已更新推荐。「全城」仍保留所有活动。');
    case 'prefs':return prefs();
    case 'interest':draft.interests=toggle(draft.interests,v);b.classList.toggle('on');return;
    case 'save':Object.assign(p,opts(),{interests:draft.interests,campus:$('#campus').checked});save();close();return go('forYou');
    case 'reset':{
      const {interests,area,when,budget,campus}=empty();
      Object.assign(p,{interests,area,when,budget,campus});save();close();return go('forYou');
    }
    case 'restore':p.hidden=[];save();close();return go('forYou');
    case 'clear':
      if(confirm('清除当前城市的偏好、喜欢、隐藏记录、关注和动态？')){
        p=empty();save();close();go('forYou');
      }return;
    case 'filter':return dialog('筛选活动',options(filters)+'<p class="sub">设定预算后将排除费用未知的活动。</p><div class="bar">'+btn('apply','应用筛选','primary')+btn('all','重置','pale')+'</div>');
    case 'apply':{const o=opts();close();return go('all',{q:filters.q,tag:filters.tag,...o})}
    case 'watch':p.watches=toggle(p.watches,filters.q);observe(filters.q);render();return toast(p.watches.includes(filters.q)?'已关注这次搜索':'已取消关注');
    case 'updates':return updates();
    case 'remove':p.watches=p.watches.filter(q=>q!==v);observe();return updates();
    case 'replay':close();return go('all',{q:v});
    case 'calendar':return calendar(v);
    case 'one':sourceRows=[items[+v]];return brief('one');
    case 'brief':sourceRows=null;return brief(filters.q||filters.tag||filters.budget>=0||filters.area!=='不限'||filters.when!=='不限'?'current':
      ['saved','forYou'].includes(filters.mode)?filters.mode:filters.mode==='campus'?'current':'recent');
    case 'group':return brief(v,shareCount);
    case 'copy':case 'share':case 'txt':return transfer(a);
  }
});
openCity(read('city'));
function countLocal(){
  const last=read('opens');
  const next=Number.isSafeInteger(last)&&last>=0?last+1:1;
  write('opens',next);
  if(!unsaved.has('opens'))$('#localOpens').textContent='本机访问 '+next.toLocaleString('zh-CN')+' 次';
}
if(!document.hidden)countLocal();
else document.addEventListener('visibilitychange',()=>{if(!document.hidden)countLocal()},{once:true});
window.CityVisits.start();
window.addEventListener('storage',e=>{
  if(e.key===prefix+'user.'+c.id){p=profile();render()}
});
function tick(){
  if(document.hidden||modal.open||clock===now())return;
  const d=now();const newDay=clock.slice(0,10)!==d.slice(0,10);
  clock=d;E=window.CityEngine.create(c,d);if(newDay)observe();
  if(mapOn&&!newDay){
    const next=E.list(p,filters);
    if(items.length===next.length&&items.every((e,i)=>next[i].id===e.id))return;
  }
  render();
}
setInterval(tick,60000);
document.addEventListener('visibilitychange',tick);
// Poll same-origin version metadata. Polling never triggers a visitor count.
if(/^https?:$/.test(location.protocol)){
  async function version(){
    if(document.hidden)return;
    try{
      const r=await fetch('./version.json',{cache:'no-store',mode:'same-origin',credentials:'omit',redirect:'error'});
      if(r.ok){
        const {version}=await r.json();
        if(/^[a-f0-9]{16}$/.test(version)&&version!==data.version)$('#fresh').hidden=false;
      }
    }catch{/* Offline reading stays available. */}
  }
  version();setInterval(version,300000);
}
})();
