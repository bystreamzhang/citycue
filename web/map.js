// Web Mercator projection. Only request visible OSM tiles after the user opens the map.
(function(){
'use strict';
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const proj=g=>[(g.lon+180)/360,(1-Math.asinh(Math.tan(g.lat*Math.PI/180))/Math.PI)/2];
const scale=z=>256*Math.pow(2,z);
function fit(points,width,height){
  const pl=points.map(x=>proj(x.geo));
  if(!pl.length)return null;
  const bounds=[0,1].map(i=>[Math.min(...pl.map(o=>o[i])),Math.max(...pl.map(o=>o[i]))]);
  let z=15;
  while(z>6&&bounds.some(([l,r],i)=>(r-l)*scale(z)>(i?height:width)-104))z--;
  return {z,center:bounds.map(([l,r])=>(l+r)/2)};
}
function groups(points,s,w,h){
  const out=[];
  for(const v of points){
    const [x,y]=proj(v.geo).map((a,i)=>(a-s.center[i])*scale(s.z)+(i?h:w)/2);
    if(x<0||y<0||x>w||y>h)continue;
    const match=out.find(m=>Math.hypot(m.x-x,m.y-y)<37);
    if(match)match.entries.push(v);
    else out.push({x,y,entries:[v]});
  }
  return out;
}
function mount(root,items,select,city){
  const positions=items.map((e,i)=>({e,i,geo:e.geo})).filter(o=>o.geo);
  const count=items.length-positions.length;
  const online=location.protocol==='https:'||location.protocol==='http:';
  const row=({e,i,geo})=>'<button class="place" data-act="detail" data-value="'+i+'"><b>'+esc(e.title)+'</b><span>'+
    esc(geo?(geo.precision==='area'?'约在 · ':'')+geo.label:'位置待核实 · '+e.place)+'</span></button>';
  const all=items.map((e,i)=>row({e,i,geo:e.geo})).join('');
  root.innerHTML='<div class="atlas"><div class="mapbox" id="mapbox" role="region" aria-label="'+esc(city.name)+'活动地图">'+
    '<div id="tiles"></div><div id="pins"></div><div id="offlineMap" hidden>底图暂不可用 · 按经纬度显示点位</div>'+
    '<div class="mapbuttons"><button id="zin" aria-label="放大">＋</button><button id="zout" aria-label="缩小">−</button><button id="zhome">全览</button></div>'+
    '<a class="attribution" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a></div>'+
    '<div class="rail"><div id="maphead"></div><div id="routes"></div></div></div>';
  const box=$('#mapbox');if(!box)return ()=>{};
  const info=$('#maphead'),routes=$('#routes');
  function showAll(){
    info.innerHTML='<b>'+positions.length+' 项已定位</b>'+(count?' · '+count+' 项待核实':'');
    routes.innerHTML=all;routes.scrollTop=0;
  }
  showAll();
  if(!positions.length){box.innerHTML='<div class="empty">暂无已核实的位置</div>';return ()=>{}}
  let w=box.clientWidth,h=box.clientHeight, state=fit(positions,w,h), drag=null, generation=0;
  const tiles=$('#tiles'),pins=$('#pins'),banner=$('#offlineMap');
  function draw(){
    const {z,center}=state, d=scale(z), left=center[0]*d-w/2,top=center[1]*d-h/2;
    const token=++generation;
    const gs=groups(positions,state,w,h);
    pins.innerHTML=gs.map(({x,y,entries},i)=>{
      const label=entries.length>1?entries.length+' 项活动':entries[0].e.title;
      const kind=entries.length>1?'group':entries[0].geo.precision;
      return '<button class="pin '+kind+'" style="left:'+x+'px;top:'+y+'px" aria-label="'+esc(label)+'" title="'+esc(label)+'" data-point="'+i+'">'+
        (entries.length>1?entries.length:ic('pin',19))+'</button>';
    }).join('');
    pins.onclick=ev=>{
      const b=ev.target.closest('[data-point]');if(!b)return;
      const entries=gs[Number(b.dataset.point)].entries;
      if(entries.length===1)return select(entries[0].i);
      routes.innerHTML=entries.map(row).join('');routes.scrollTop=0;
      info.innerHTML='<b>这里有 '+entries.length+' 项</b><button id="allpins">显示全部</button>';
      $('#allpins').onclick=showAll;
      if(w<620)info.scrollIntoView({block:'nearest'});
    };
    const show=online;
    banner.hidden=show;
    const batch=document.createDocumentFragment();
    if(show){
      for(let y=Math.floor(top/256);y<=Math.floor((top+h-1)/256);y++){
        for(let x=Math.floor(left/256);x<=Math.floor((left+w-1)/256);x++){
          if(x<0||y<0||x>=2**z||y>=2**z)continue;
          const img=document.createElement('img');
          img.width=img.height=256;img.alt='';img.draggable=false;
          img.style.left=(x*256-left)+'px';img.style.top=(y*256-top)+'px';
          img.referrerPolicy='strict-origin-when-cross-origin';
          img.onerror=()=>{img.hidden=true;if(token===generation)banner.hidden=false};
          img.src='https://tile.openstreetmap.org/'+z+'/'+x+'/'+y+'.png';batch.append(img);
        }
      }
    }
    tiles.replaceChildren(batch);
  }
  function zoom(step){
    state.z=clamp(state.z+step,6,18);draw();
  }
  $('#zin').onclick=()=>zoom(1);$('#zout').onclick=()=>zoom(-1);
  $('#zhome').onclick=()=>{state=fit(positions,w,h);showAll();draw()};
  box.onpointerdown=ev=>{
    if(ev.target.closest('button,a')||ev.button!==0||drag)return;
    drag={id:ev.pointerId,x:ev.clientX,y:ev.clientY};box.setPointerCapture(ev.pointerId);
  };
  box.onpointermove=ev=>{
    if(!drag||drag.id!==ev.pointerId)return;
    tiles.style.transform=pins.style.transform='translate('+(ev.clientX-drag.x)+'px,'+(ev.clientY-drag.y)+'px)';
  };
  box.onpointerup=box.onpointercancel=ev=>{
    if(!drag||drag.id!==ev.pointerId)return;
    const delta=[ev.clientX-drag.x,ev.clientY-drag.y];drag=null;
    tiles.style.transform=pins.style.transform='';
    state.center=state.center.map((v,i)=>clamp(v-delta[i]/scale(state.z),0,1));draw();
  };
  const observer=new ResizeObserver(()=>{
    if(box.clientWidth===w&&box.clientHeight===h)return;
    w=box.clientWidth;h=box.clientHeight;state=fit(positions,w,h);draw();
  });
  observer.observe(box);draw();
  return ()=>{observer.disconnect();generation++};
}
window.CityMap={proj,fit,groups,mount};
})();
