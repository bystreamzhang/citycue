/* Run with node tests/engine.cjs. The fixtures stay valid after catalog refreshes. */
'use strict';
const assert=require('node:assert/strict');
const {create}=require('../web/engine');
const NOW='2026-12-22T12:00'; // Tuesday
const event=(id,obj={})=>({
  id,title:'测试活动'+id,kind:'展览',district:'测试区',place:'馆内三楼',
  start:'2026-12-20',end:'2027-01-04',price:0,source:'测试来源',url:'https://example.org/'+id,
  tags:[],...obj
});
const fixtures=[
  event('paint',{tags:['光谷','艺术','画展'],closed:[1]}),
  event('photo',{tags:['光谷','摄影'],closed:[1],permanent:true,end:''}),
  event('ticket',{price:50,from_price:true,tags:['光谷','绘画']}),
  event('film',{kind:'休闲',tags:['放映','喜剧'],start:'2026-12-27T14:30',end:''}),
  event('film2',{kind:'休闲',tags:['电影','喜剧'],start:'2026-12-27T14:00',end:'2026-12-27T16:00'}),
  event('folk',{kind:'演出',tags:['光谷','民谣','民谣'],start:'2026-12-24T20:00',end:'',price:120}),
  event('gig',{kind:'演出',tags:['民谣'],price:100,start:'2026-12-30T20:00',end:''}),
  event('tbd',{kind:'演出',tags:['免费'],price:null}),
  event('daily',{kind:'市集',daily:true,start:'2026-12-20T09:00',end:'2027-01-01T12:00'}),
  event('future',{kind:'比赛',tags:['AI','校园'],deadline:true,start:'2027-04-01',end:'',price:null}),
  event('expired',{start:'2026-12-18',end:''}),
  event('oldFilm',{kind:'休闲',tags:['电影'],start:'2026-12-22T08:00',end:'2026-12-22T12:00'}),
  event('removed',{revoked:true})
];
const make=(events=fixtures,name='武汉',clock=NOW)=>create({id:'test',name,events,updated:'2026-12-21'},clock);
const E=make(), all={mode:'all'};
const ids=rows=>rows.map(e=>e.id).sort();
const search=q=>ids(E.list({},{...all,q}));
const at=(rows,id)=>rows.find(e=>e.id===id);
let passed=0;
function test(name,fn) {
  try {fn();passed++}
  catch(err){console.error('FAIL',name);throw err}
}
test('public talks and sports stay discoverable alongside campus notices',()=>{
  const demo=make([event('reading',{kind:'讲座'}),event('sport',{kind:'比赛'}),
    event('lab',{kind:'讲座',url:'https://maths.hust.edu.cn/x'}),event('club',{kind:'活动',tags:['校园']})]);
  assert.deepEqual(ids(demo.list()),['reading','sport']);
  assert.deepEqual(ids(demo.list({},{mode:'campus'})),['club','lab']);
  assert.deepEqual(ids(demo.list({},{q:'讲座'})),['lab','reading']);
});
test('different sessions keep separate likes and dates without crowding the first page',()=>{
  const repeat=[event('one',{kind:'演出',title:'音乐剧 · 跨年夜',start:'2026-12-31'}),
    event('two',{kind:'演出',title:'音乐剧 · 元旦午场',start:'2027-01-01'})];
  const many=make([...repeat,...Array.from({length:10},(_,i)=>event('unique'+i))]);
  const likes={stars:['one'],interests:['演出']};
  const rows=many.list(likes);
  assert.equal(rows.length,12);
  assert.equal(rows.slice(0,9).filter(e=>e.title.startsWith('音乐剧')).length,1);
  assert.deepEqual(ids(many.list(likes,{mode:'saved'})),['one']);
  assert.deepEqual(ids(make(repeat).list()),['one','two']);
});
test('catalog independent of preferences and feedback',()=>{
  const p={when:'今天',budget:0,area:'光谷',stars:['folk'],hidden:['paint','film']};
  assert.deepEqual(ids(E.list(p,all)),ids(E.list({},all)));
  assert.equal(E.list(p,all).length,10);
  assert.deepEqual(ids(E.list(p,{mode:'campus'})),['future']);
  assert.deepEqual(ids(E.list(p,{mode:'archive'})),['expired','oldFilm']);
  assert.ok(!ids(E.list(p)).includes('paint'));
  assert.ok(!ids(E.list({})).includes('future'));
  assert.ok(ids(E.list({campus:true})).includes('future'));
  assert.ok(!ids(E.list({stars:['removed']},{mode:'saved'})).length);
});
test('saved history includes expired, sorted after active',()=>{
  const result=E.list({stars:['expired','film']},{mode:'saved'});
  assert.deepEqual(result.map(e=>e.expired),[false,true]);
  assert.equal(E.brief(result,'想去').includes('https://example.org/expired'),false);
});
test('likes deduplicate and undo exactly',()=>{
  const p={stars:['folk','folk','missing']};
  assert.deepEqual(E.weights(p),{演出:3,光谷:3,民谣:3});
  assert.equal(E.list(p)[0].id,'gig');
  assert.match(E.list(p)[0].why.join(','),/民谣/);
  assert.deepEqual(E.weights({stars:[]}),{});
  assert.deepEqual(E.list({stars:[]}),E.list({}));
});
test('cold start spreads similar candidates across the first screen',()=>{
  const rows=[event('a',{place:'一楼'}),event('b',{place:'二楼'}),event('c',{kind:'户外',place:'开放广场'})];
  const engine=make(rows);
  assert.deepEqual(engine.list({}).map(e=>e.id),['a','c','b']);
  assert.deepEqual(engine.list({},all).map(e=>e.id),['a','b','c']);
});
test('weight cap and no status learning',()=>{
  const rows=Array.from({length:6},(_,i)=>event('x'+i,{tags:['需预约','摄影','拍照']}));
  assert.deepEqual(make(rows).weights({stars:rows.map(e=>e.id)}),{摄影:9,展览:9});
});
test('selected tags, location and time preference',()=>{
  assert.equal(E.list({interests:['民谣']})[0].id,'folk');
  assert.equal(E.list({interests:['摄影']})[0].id,'photo');
  assert.equal(E.list({area:'光谷',when:'晚上',budget:150})[0].id,'folk');
  assert.deepEqual(ids(E.list({when:'晚上',budget:100})),['gig']);
  assert.equal(E.list({when:'今天'},{when:'本周末'}).length,0);
  assert.equal(E.list({when:'晚上'},{q:'下午'}).length,0);
});
test('exact tags, venue and spending filters',()=>{
  assert.deepEqual(ids(E.list({},{...all,tag:'摄影'})),['photo']);
  assert.deepEqual(ids(E.list({},{...all,tag:'摄'})),[]);
  assert.deepEqual(ids(E.list({},{...all,area:'光谷',budget:0})),['paint','photo']);
  assert.equal(E.list({},{...all,area:'其他区'}).length,0);
  assert.equal(E.price({price:null}),'费用待核实');
  assert.equal(E.price({price:50,from_price:true}),'50 元起');
  assert.ok(!E.tags({tags:['免费']}).includes('免费'));
});
test('weekends, closure and exact dates',()=>{
  assert.deepEqual(search('周末光谷有哪些免费展览'),['paint','photo']);
  assert.deepEqual(search('今天光谷免费展览'),[]);
  assert.deepEqual(search('武汉本周末下午有免费的电影吗？'),['film','film2']);
  assert.deepEqual(search('本周六的电影'),[]);
  assert.deepEqual(search('明天光谷免费展览'),['paint','photo']);
  assert.deepEqual(search('2026年2月31日'),[]);
  assert.deepEqual(search('1月1日市集'),['daily']);
  assert.deepEqual(search('下周末市集'),[]);
});
test('daily hours and far future activities',()=>{
  assert.deepEqual(search('今天市集'),[]);
  assert.deepEqual(search('明天上午市集'),['daily']);
  assert.deepEqual(search('明天下午市集'),[]);
  assert.deepEqual(search('华科 AI 比赛'),['future']);
  assert.deepEqual(search('最近一周华科 AI 比赛'),[]);
  assert.ok(!ids(E.list({},{mode:'recent'})).includes('gig'));
  assert.ok(!ids(E.list({},{mode:'recent'})).includes('future'));
  assert.deepEqual(search('光谷听现场'),['folk']);
});
test('budgets never include unverified amounts',()=>{
  assert.deepEqual(search('150元以内的演出'),['folk','gig']);
  assert.deepEqual(search('免费演出'),[]);
  assert.deepEqual(search('低于120元的演出'),['gig']);
  assert.deepEqual(search('100元以内的演出'),['gig']);
});
test('time conflict is local and does not change public order',()=>{
  const rows=E.list({stars:['film']},all);
  assert.deepEqual(at(rows,'film2').conflicts,['测试活动film']);
  assert.deepEqual(rows.map(e=>e.id),E.list({},all).map(e=>e.id));
});
test('multi-city scope and no stale profile mutation',()=>{
  const city2=make([event('other',{district:'新城区',kind:'演出',price:80})],'乙城');
  const p=Object.freeze({stars:Object.freeze(['film'])});
  assert.deepEqual(city2.weights(p),{});
  assert.deepEqual(ids(city2.list(p,{q:'乙城新城区演出'})),['other']);
  assert.deepEqual(E.list(p,{q:'乙城新城区演出'}),[]);
  assert.equal(city2.brief(E.list({}),'旧城市'),'');
});
test('summary uses only authoritative fields',()=>{
  const rows=E.list({stars:['film'],interests:['喜剧']},{...all,tag:'电影'});
  const one={...at(rows,'film2'),title:'私密文字',url:'https://example.com/private'};
  const message=E.brief([one,one],'推荐');
  assert.match(message,/https:\/\/example.org\/film2/);
  assert.match(message,/2026-12-27 14:00/);
  assert.match(message,/免费/);
  assert.match(message,/请推荐/);
  assert.doesNotMatch(message,/私密文字|private|明星|喜剧|喜欢过|测试活动film\b/);
  assert.equal((message.match(/https:\/\//g)||[]).length,1);
  assert.equal(E.brief([],'近期活动'),'');
});
test('calendar emits one visit for long exhibitions',()=>{
  const rows=E.list({},{...all,when:'本周末'});
  const ics=E.ics([at(rows,'paint'),at(rows,'daily'),at(rows,'film'),at(rows,'film')]);
  assert.equal((ics.match(/BEGIN:VEVENT/g)||[]).length,3);
  assert.match(ics,/DTSTART;VALUE=DATE:20261226\r\nDTEND;VALUE=DATE:20261227/);
  assert.match(ics,/DTSTART:20261226T010000Z\r\nDTEND:20261226T040000Z/);
  assert.match(ics,/DTSTART:20261227T063000Z/);
  assert.equal(E.ics(E.list({},{mode:'archive'})),'');
});
test('a chosen date respects closures, daily hours and the actual calendar',()=>{
  const on=when=>E.list({},{...all,when});
  const open=on('2026-12-26');
  assert.ok(open.length && open.every(e=>e.suggested==='2026-12-26'));
  assert.match(E.ics([at(open,'photo')]),/DTSTART;VALUE=DATE:20261226/);
  assert.equal(at(on('2026-12-29'),'photo'),undefined);
  assert.deepEqual(on('2027-02-30'),[]);
});
test('calendar protects property boundaries and Unicode',()=>{
  const engine=make([event('custom',{title:'换行\r\nBEGIN:VEVENT,;\\',place:'🛶活动地点'.repeat(32)})]);
  const ics=engine.ics(engine.list({}));
  assert.equal((ics.match(/\r\nBEGIN:VEVENT/g)||[]).length,1);
  for (const line of ics.split('\r\n')) assert.ok(Buffer.byteLength(line)<=75);
  assert.ok(ics.replace(/\r\n /g,'').includes('🛶活动地点'.repeat(32)));
});
test('overnight keeps one timed interval',()=>{
  const engine=make([event('overnight',{start:'2026-12-31T23:00',end:'2027-01-01T00:30'})]);
  assert.equal(engine.list({},{q:'1月1日晚上'}).length,0);
  assert.equal(engine.list({},{q:'12月31日晚上'}).length,1);
  const ics=engine.ics(engine.list({}));
  assert.match(ics,/DTSTART:20261231T150000Z\r\nDTEND:20261231T163000Z/);
});
test('outdoor is a constraint and a public tournament is searchable as a competition',()=>{
  const catalog=make([event('park',{tags:['户外']}),event('room',{tags:['室内']}),
    event('walk',{kind:'户外'}),event('game',{kind:'体育',tags:['羽毛球','运动','赛事']})]);
  const find=q=>ids(catalog.list({},{q}));
  assert.deepEqual(find('户外展览'),['park']);
  assert.deepEqual(find('户外'),['park','walk']);
  assert.deepEqual(find('羽毛球比赛'),['game']);
});
console.log('CityCue engine passed '+passed+' checks.');
