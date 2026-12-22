// A page view is a single foreground load of the public CityCue homepage.
// Do not import remote scripts or send the actual URL, identifiers or preferences.
(function(){
'use strict';
const home='https://bystreamzhang.github.io/citycue/';
const service='https://busuanzi.9420.ltd/api';
const eligible=location.origin==='https://bystreamzhang.github.io' &&
  ['/citycue/','/citycue/index.html'].includes(location.pathname) && window.top===window.self;
const restricted=navigator.globalPrivacyControl===true || navigator.doNotTrack==='1' || window.doNotTrack==='1';
const key='citycue.v1.skipVisits';
let used=false,started=false,blocked=false,disabled=false;
try{disabled=localStorage.getItem(key)==='yes'}catch{blocked=true}
const valid=n=>Number.isSafeInteger(n)&&n>=0;
const el=id=>document.querySelector('#'+id);
let saved=null;
try{saved=JSON.parse(el('homeSnapshot')?.textContent||'null')}catch{/* Ignore a damaged copy. */}
function paint(row,message){
  if(row && valid(row.uv) && valid(row.pv)){
    el('visitors').textContent=row.uv.toLocaleString('zh-CN');
    el('views').textContent=row.pv.toLocaleString('zh-CN');
    el('uvInfo').hidden=el('pvInfo').hidden=false;
    el('localOpens').hidden=true;
    el('statsNote').textContent=row.at?row.at.slice(0,10)+' 快照':'';
  }else{
    el('statsNote').textContent=message;
  }
}
async function record(){
  if(used||!eligible||restricted||disabled||document.hidden||document.prerendering)return;
  used=true;
  let timeout;
  try{
    const cancel=new AbortController();
    timeout=setTimeout(()=>cancel.abort(),6000);
    const reply=await fetch(service,{method:'POST',mode:'cors',headers:{'x-bsz-referer':home},
      credentials:'omit',referrerPolicy:'no-referrer',cache:'no-store',redirect:'error',signal:cancel.signal});
    if(reply.ok){
      const res=await reply.json(), d=res?.data;
      if(res?.success===true && valid(d?.page_pv)&&d.page_pv>0 && valid(d?.page_uv)){
        paint({pv:d.page_pv,uv:d.page_uv},'');
        return;
      }
    }
  }catch{/* Never retry a POST. The server may have counted a timed-out request. */}
  finally{clearTimeout(timeout)}
  paint(saved,'全站统计暂不可用');
}
function start(){
  if(started||!eligible)return;
  started=true;
  paint(saved,'');
  if(restricted||disabled)return;
  if(document.hidden||document.prerendering){
    document.addEventListener('visibilitychange',record);
    document.addEventListener('prerenderingchange',record);
  }else record();
}
function setting(){
  if(!eligible)return '<p class="sub">本页不参与全站统计。</p>';
  if(restricted)return '<p class="sub">已遵循浏览器隐私设置，本次未参与统计。</p>';
  return '<button class="pale" data-act="visits">'+(disabled?'允许本机参与统计':'关闭本机访问统计')+'</button>'+
    (blocked?'<p class="sub">浏览器不允许保存设置，也可启用浏览器的 DNT 或 GPC。</p>':'');
}
function toggle(){
  if(restricted||!eligible)return false;
  try{localStorage.setItem(key,disabled?'no':'yes')}
  catch{blocked=true;return false}
  disabled=!disabled;
  return true;
}
window.CityVisits={start,setting,toggle};
})();
