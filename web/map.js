// WGS84 points and local artwork share one projection. Nothing is fetched.
(function(){
'use strict';
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const proj=g=>[(g.lon+180)/360,(1-Math.asinh(Math.tan(g.lat*Math.PI/180))/Math.PI)/2];
const scale=z=>256*Math.pow(2,z);
function fit(points,width,height){
  const pl=points.map(x=>proj(x.geo));
  if(!pl.length)return null;
  const bounds=[0,1].map(i=>[Math.min(...pl.map(o=>o[i])),Math.max(...pl.map(o=>o[i]))]);
  const span=bounds.map(([a,b])=>b-a);
  const z=clamp(Math.log2(Math.min(Math.max(96,width-110)/(256*span[0]),Math.max(96,height-105)/(256*span[1]))),6,12.6);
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
function basemap(atlas,state,w,h,pins){
  const d=scale(state.z);
  const xy=([lon,lat])=>proj({lon,lat}).map((n,i)=>Math.round((n-state.center[i])*d+(i?h:w)/2));
  const lines=(key,closed=false)=>(atlas[key]||[]).map(section=>
    'M'+section.map(pt=>xy(pt).join(' ')).join('L')+(closed?'Z':'')).join('');
  const layer=(key,fill,outline,size,extra='',closed=false)=>{
    const points=lines(key,closed);
    return points?'<path fill="'+fill+'" stroke="'+outline+'" stroke-width="'+size+'" '+extra+' d="'+points+'"/>':'';
  };
  const factor=clamp(2**((state.z-10)*0.28),0.72,2.2);
  const shapes=layer('park','#cfe6c3','#c1deb9',1,'',true)+
    layer('water','#a7dbea','#94cddf',1,'',true)+layer('river','none','#a7dbea',3.6*factor)+layer('land','#f6f2e7','none',0,'',true)+
    layer('minor','none','#fffefc',2.4*factor)+layer('road','none','#e1d6b9',5.2*factor)+
    layer('road','none','#fffef7',3.8*factor)+layer('rail','none','#afa99e',1.5*factor,'stroke-dasharray="5 4"');
  // Reserve all activity buttons before placing labels.
  const taken=[
    ...pins.map(p=>[p.x-21,p.y-21,p.x+21,p.y+21])];
  const labels=[],seen=new Set();
  function write(x,y,name,kind,move){
    const sz=kind==='district'?(w>450?16:14):kind==='venue'?12:13;
    const half=name.length*sz/2+4;
    if(seen.has(name))return;
    const opts=move?[[x,y+30],[x,y-30],[x+half+21,y],[x-half-21,y]]:[[x,y]];
    if(kind==='district')opts.push([x,y-18],[x,y+18],[x-19,y],[x+19,y]);
    for(const [cx,cy] of opts){
      const a=cx-half,b=cy-sz/2-4,u=cx+half,v=cy+sz/2+4;
      if(a<3||u>w-3||b<3||v>h-3||taken.some(([l,t,r,k])=>a<r&&u>l&&b<k&&v>t))continue;
      labels.push('<text x="'+cx+'" y="'+cy+'" class="label-'+esc(kind)+'" font-size="'+sz+'">'+esc(name)+'</text>');
      seen.add(name);taken.push([a,b,u,v]);break;
    }
  }
  const towns=(atlas.labels||[]).filter(e=>e[4]<=Math.round(state.z)).sort((a,b)=>a[4]-b[4]);
  const label=entry=>write(...xy(entry),entry[2],entry[3],false);
  towns.filter(e=>e[3]==='district'||e[3]==='water').forEach(label);
  for(const p of pins){
    const names=new Set(p.entries.map(o=>o.geo.label.split(' · ')[0]));
    if(names.size===1){
      const name=names.values().next().value;
      if(name.length<=14)write(p.x,p.y,name,'venue',true);
    }
  }
  towns.filter(e=>e[3]!=='district'&&e[3]!=='water').forEach(label);
  return '<svg aria-hidden="true" width="100%" height="100%" viewBox="0 0 '+w+' '+h+'" stroke-linejoin="round" stroke-linecap="round">'+
    shapes+'<g text-anchor="middle" dominant-baseline="central" stroke="#fffdf6" stroke-width="3.4" paint-order="stroke" font-weight="600">'+labels.join('')+'</g></svg>';
}
function mount(root,items,select,city){
  const positions=items.map((e,i)=>({e,i,geo:e.geo})).filter(o=>o.geo);
  const count=items.length-positions.length;
  const atlas=JSON.parse($('#atlasData')?.textContent||'{}')[city.id]||{};
  const row=({e,i,geo})=>'<button class="place" data-act="detail" data-value="'+i+'"><b>'+esc(e.title)+'</b><span>'+
    esc(geo?(geo.precision==='area'?'约在 · ':'')+geo.label:'位置待核实 · '+e.place)+'</span></button>';
  const all=items.map((e,i)=>row({e,i,geo:e.geo})).join('');
  root.innerHTML='<div class="atlas"><div class="mapcolumn">'+
    '<div class="mapbar"><div class="mapname">'+esc(city.name)+' · 活动示意图</div>'+
    '<div class="mapbuttons" role="group" aria-label="地图范围与缩放">'+
    '<button id="zcore">城区</button><button id="zhome">全览</button>'+
    '<button id="zout" aria-label="缩小">−</button><button id="zin" aria-label="放大">＋</button></div></div>'+
    '<div class="mapbox" id="mapbox" role="region" aria-label="'+esc(city.name)+'活动地图">'+
    '<div id="drawing"></div><div id="pins"></div></div>'+
    '<div class="maplegend"><div class="keymap">场馆<i></i>大致位置</div>'+
    '<div class="mapcredit"><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a> · <a href="https://mapcarta.com/" target="_blank" rel="noopener noreferrer">Mapcarta</a></div></div></div>'+
    '<div class="rail"><div id="maphead"></div><div id="routes"></div></div></div>';
  const box=$('#mapbox');if(!box)return ()=>{};
  const info=$('#maphead'),routes=$('#routes');
  function showAll(){
    info.innerHTML='<b>'+positions.length+' 项已定位</b>'+(count?' · '+count+' 项未标点':'');
    routes.innerHTML=all;routes.scrollTop=0;
  }
  showAll();
  if(!positions.length){box.parentNode.querySelector('.mapbuttons').hidden=true;box.innerHTML='<div class="empty">暂无已核实的位置</div>';return ()=>{}}
  let w=box.clientWidth,h=box.clientHeight, state=fit(positions,w,h), drag=null;
  const drawing=$('#drawing'),pins=$('#pins');
  const pts=positions.map(o=>proj(o.geo));
  const edges=[0,1].map(i=>[Math.min(...pts.map(p=>p[i])),Math.max(...pts.map(p=>p[i]))]);
  const home=()=>fit(positions,w,h);
  const bounds={wuhan:[114.18,30.46,114.48,30.67],fuzhou:[119.26,26.02,119.36,26.115]}[city.id];
  const core=positions.filter(({geo:g})=>bounds&&g.lon>=bounds[0]&&g.lon<=bounds[2]&&g.lat>=bounds[1]&&g.lat<=bounds[3]);
  $('#zcore').hidden=!core.length||core.length===positions.length;
  $('#zcore').onclick=()=>{state=fit(core,w,h);showAll();draw()};
  function draw(){
    if(!(w&&h))return;
    const min=home().z;
    state.z=clamp(state.z,min,14);
    state.center=state.center.map((v,i)=>clamp(v,edges[i][0],edges[i][1]));
    $('#zin').disabled=state.z>=14;
    $('#zout').disabled=state.z<=min;
    const gs=groups(positions,state,w,h);
    if(!$('#allpins')){
      const inView=gs.reduce((sum,g)=>sum+g.entries.length,0);
      if(inView<positions.length)info.innerHTML='<b>图内 '+inView+' 项 · 共定位 '+positions.length+' 项</b>';
      else info.innerHTML='<b>'+positions.length+' 项已定位</b>'+(count?' · '+count+' 项未标点':'');
    }
    drawing.innerHTML=basemap(atlas,state,w,h,gs);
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
      pins.querySelectorAll('.pin').forEach(node=>node.classList.toggle('chosen',node===b));
      const focus=fit(entries,w,h);
      const expand=state.z<14 && entries.some(o=>o.geo.lon!==entries[0].geo.lon||o.geo.lat!==entries[0].geo.lat);
      info.innerHTML='<b>这里有 '+entries.length+' 项</b>'+(expand?'<button id="nearby">放大此处</button>':'')+'<button id="allpins">显示全部</button>';
      if(expand)$('#nearby').onclick=()=>{state={center:focus.center,z:Math.min(14,Math.max(state.z+1,focus.z))};draw();$('#nearby').hidden=true};
      $('#allpins').onclick=()=>{showAll();draw()};
      if(w<620)info.scrollIntoView({block:'nearest'});
    };

  }
  function zoom(step){
    state.z+=step;draw();
  }
  $('#zin').onclick=()=>zoom(1);$('#zout').onclick=()=>zoom(-1);
  $('#zhome').onclick=()=>{state=fit(positions,w,h);showAll();draw()};
  box.onpointerdown=ev=>{
    if(ev.target.closest('button,a')||ev.button!==0||drag)return;
    drag={id:ev.pointerId,x:ev.clientX,y:ev.clientY};box.setPointerCapture(ev.pointerId);
  };
  box.onpointermove=ev=>{
    if(!drag||drag.id!==ev.pointerId)return;
    drawing.style.transform=pins.style.transform='translate('+(ev.clientX-drag.x)+'px,'+(ev.clientY-drag.y)+'px)';
  };
  box.onpointerup=box.onpointercancel=ev=>{
    if(!drag||drag.id!==ev.pointerId)return;
    const delta=[ev.clientX-drag.x,ev.clientY-drag.y];drag=null;
    drawing.style.transform=pins.style.transform='';
    state.center=state.center.map((v,i)=>clamp(v-delta[i]/scale(state.z),0,1));draw();
  };
  const observer=new ResizeObserver(()=>{
    if(box.clientWidth===w&&box.clientHeight===h)return;
    w=box.clientWidth;h=box.clientHeight;state=home();showAll();draw();
  });
  observer.observe(box);draw();
  return ()=>observer.disconnect();
}
window.CityMap={proj,fit,groups,basemap,mount};
})();
