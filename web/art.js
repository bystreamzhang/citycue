'use strict';
const $=s=>document.querySelector(s);
const paths={
people:'M12 21v-2a5 5 0 0 0-5-5H6a5 5 0 0 0-5 5v2M10.5 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M15 3.5a4 4 0 0 1 0 7.5M16 14a6 6 0 0 1 6 6v1',
views:'M2 12Q12-4 22 12Q12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
copy:'M8 8h13v13H8zM16 5V3H3v13h2',
share:'M4 12v8h16v-8M12 15V3m-5 5 5-5 5 5',
list:'M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',
pin:'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0M15 10a3 3 0 1 0-6 0 3 3 0 1 0 6 0',
tune:'M3 7h4m4 0h10M3 17h10m4 0h4M7 4h4v6H7zM13 14h4v6h-4z',
search:'M18 10a8 8 0 1 0-16 0 8 8 0 1 0 16 0m-2 6 6 6',
arrow:'M4 12h16m-6-6 6 6-6 6',
heart:'M12 21S2 15 2 8a5.5 5.5 0 0 1 10-3A5.5 5.5 0 0 1 22 8c0 7-10 13-10 13Z',
time:'M22 12a10 10 0 1 0-20 0 10 10 0 1 0 20 0M12 6v6l4 2',
spark:'M10 3l2.4 6.6L19 12l-6.6 2.4L10 21l-2.4-6.6L1 12l6.6-2.4zM19 1v6m-3-3h6',
close:'m6 6 12 12M6 18 18 6',bell:'M4 17h16l-2-4V9a6 6 0 1 0-12 0v4zM10 20q2 3 4 0M12 2v1',
book:'M5 3h14v18l-7-5-7 5z',next:'M8 5l7 7-7 7',
cal:'M3 5h18v16H3zM3 10h18M7 2v6M17 2v6M8 15h8',
eye:'M3 3l18 18M9 5q7-2 13 7l-3 4M6 7l-4 5q6 9 14 6M10 10a3 3 0 0 0 4 4',
};
const ic=(n,w=18)=>'<svg width="'+w+'" height="'+w+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[n]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(n=>n.innerHTML=ic(n.dataset.icon));
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safe=s=>/^https:\/\/[^\s]+$/.test(s)?esc(s):'#';
const rep=(n,fn)=>Array.from({length:n},(_,i)=>fn(i)).join('');
function art(e){
const n=[...e.id].reduce((n,x)=>n+x.charCodeAt(0),0);
const {kind:k,tags:t}=e;
let body='',bg='#f4d49a';
if(t.includes('电影')){
 bg=['#b5d6d1','#ffd58d','#ebb7a7'][n%3];
 body='<circle cx="312" cy="45" r="110" fill="#f7f2d4"/><g transform="rotate(-12 200 75)"><path d="M-40 60h500v85H-40z" fill="#184241"/>'+rep(23,i=>'<path d="M'+(i*22-45)+' 66h12v7h-12zm0 65h12v7h-12z" fill="'+bg+'"/>')+rep(6,i=>'<rect x="'+(i*91-45)+'" y="79" width="84" height="46" rx="4" fill="#56877d"/>')+'</g><circle cx="240" cy="71" r="81" fill="#284247"/><circle cx="240" cy="71" r="73" fill="#ea7743"/>'+rep(5,i=>'<circle cx="240" cy="26" r="19" transform="rotate('+72*i+' 240 71)" fill="#532f31"/>')+'<circle cx="240" cy="71" r="10" fill="#fff1c9"/>';
}else if(k==='市集'||t.includes('灯会')){
 bg=t.includes('灯会')?'#294f67':'#ffce90';
 body='<circle cx="307" cy="82" r="78" fill="#ffe8b4"/><path d="M0 156V99l60-24 50 23 51-12 62 23 59-24 60 10 58-17v78" fill="#a55a43"/>'+rep(5,i=>'<g transform="translate('+(12+i*92)+' '+(110+i*17%27)+')"><path d="M0 0h70v55H0z" fill="#1f5651"/><path fill="#ffd692" d="M10 6h50v32H10z"/><path d="M-8 0l11-21h64L78 0z" fill="'+(i%2?'#ef7541':'#348678')+'"/>'+rep(4,j=>'<path fill="#ffedbb" d="M'+(4+j*16)+'-21h8L'+(8+j*18)+' 0h-10z"/>')+'</g>')+'<path d="M0 4Q226 62 400 0" fill="none" stroke="#573931" stroke-width="2"/>'+rep(7,i=>'<g transform="translate('+(i*62+13)+' '+(8+24*Math.sin(i*.51))+')"><path d="M0 0v41" stroke="#993c2f" stroke-width="2"/><ellipse cy="16" rx="15" ry="12" fill="#df5735"/><ellipse cy="16" rx="8" ry="12" fill="#ff9752"/><path d="M-5 4H5m-10 24H5" stroke="#783b2c" stroke-width="3"/></g>');
}else if(k==='演出'){
 bg=n%2?'#2e3658':'#263749';
 body='<path fill="#ae5345" d="M70-5h37l140 162H112z"/><path fill="#e0734b" d="M328-5h34l-52 165H117Z"/><circle cx="242" cy="87" r="68" fill="#f9bb63"/>'+rep(16,i=>'<path d="M'+(i*29)+' 0L244 163" stroke="#ffdb8b" opacity=".2"/>')+'<g fill="#182632"><circle cx="227" cy="66" r="13"/><path d="M195 160l10-69q19-24 39-7l21 21 36-27 3 7-38 38-19-8 9 45M254 79l8-13 10 6-13 11"/><path d="M262 74v87M228 91l35-19" stroke="#182632" stroke-width="4"/>'+rep(29,i=>'<circle cx="'+i*15+'" cy="'+(148+i*31%17)+'" r="17"/>')+'<path d="M55 154L40 104l20 34 14-42-5 62M324 158l-15-48 18 27 29-42-15 60"/></g>';
}else if(k==='户外'){
 bg='#bcded2';body='<circle cx="269" cy="51" r="47" fill="#ffbf61"/><path d="M0 88Q93 4 151 63T259 72T400 41V150H0" fill="#65a898"/><path d="M0 94Q65 48 154 85T292 83T400 60V169H0" fill="#257d70"/><path fill="#83ccbf" d="M0 103h400v54H0z"/>'+rep(26,i=>'<path d="M'+(i*39%386)+' '+(i*17%46+106)+'h'+(i%5*6+3)+'" stroke="#f7ebbd" stroke-width="2"/>')+'<path d="M-10 90L177 160H0M289 158L400 94V160" fill="#135047"/>'+rep(8,i=>'<circle cx="'+(i*13)+'" cy="'+(67+i*7)+'" r="'+(32-i*2)+'" fill="'+(i%2?'#317961':'#155950')+'"/>')+'<path d="M202 118h60l-10 7h-39Z" fill="#a74f2f"/><path d="M230 76v40h-26z" fill="#fffae9"/>';
}else if(k==='展览' && t.includes('博物馆')){
 bg=t.includes('元青花')?'#9dbbc7':'#e8cc98';body='<path d="M0 160V90q70-70 183 30t220-70v110" fill="#d3a06b"/><circle cx="275" cy="74" r="121" fill="#f6eac8"/>'+rep(8,i=>'<path d="M'+(126+i*33)+' 0v152" stroke="#865837" opacity=".13"/>')+(t.includes('元青花')?'<path d="M193 8h63c-45 40 55 36 17 118l-6 18h-85l-8-18C139 44 236 48 193 8" fill="#fdf9ec"/><path d="M190 48q36 12 71 0m-89 30h105m-100 45h93m-86 12h79" stroke="#205e93" stroke-width="6"/>'+rep(4,i=>'<circle cx="'+(190+i*24)+'" cy="99" r="10" fill="#2f6caa"/>'):'<path fill="#8e5339" d="M82 157V65h73V26h136v39h65v92"/><path fill="#c38751" d="M166 28h114v122H166Z"/><path fill="#5e4938" d="M137 29l85-25 85 25M66 70l86-27v27m143-27v27h74"/>'+rep(10,i=>'<path fill="#463e37" d="M'+(99+i*26)+' 138V92q9-19 17 0v46z"/>')+'<circle cx="223" cy="54" r="19" fill="#f8e6be"/><path d="M223 40v14l10 6" fill="none" stroke="#684331" stroke-width="3"/>');
}else{
 const pal=[['#feddae','#e1774d','#246563'],['#b3d8d5','#e8a343','#285269'],['#b2c1e0','#fb8d69','#3b4872'],['#edc1b4','#e87045','#384c4d']][n%4];bg=pal[0];body='<circle cx="126" cy="53" r="79" fill="'+pal[1]+'"/><path d="M0 99L132 36l115 124H0Z" fill="'+pal[2]+'"/><path d="M229 160V54a58 58 0 1 1 116 0v104" fill="#fff2d8"/>'+rep(10,i=>'<path d="M'+(209-i*5)+' 160V70a78 78 0 0 1 '+(156+i*10)+' 0v90" fill="none" stroke="'+pal[2]+'" stroke-width="2"/>')+'<circle cx="286" cy="84" r="35" fill="'+pal[1]+'"/><path fill="#ffce69" d="M234 160l38-70 71 70Z"/>';
}
return '<div class="poster"><svg viewBox="0 0 400 155" aria-hidden="true" preserveAspectRatio="xMidYMid slice"><rect width="400" height="155" fill="'+bg+'"/>'+body+'</svg></div>';
}
