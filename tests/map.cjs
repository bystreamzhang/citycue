'use strict';
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const window={};
vm.runInNewContext(fs.readFileSync(__dirname+'/../web/map.js','utf8'),{window,esc:s=>s});
const {fit,proj,groups,basemap}=window.CityMap;
assert.equal(proj({lat:0,lon:0}).join(','),'0.5,0.5');
assert.equal(fit([],365,355),null);
const sample=[{geo:{lat:26.05,lon:119.3}},{geo:{lat:26.05,lon:119.3}},{geo:{lat:26.18,lon:119.1}}];
assert.equal(groups(sample,fit(sample,500,400),500,400).length,2);
assert.equal(groups(sample,fit(sample,500,400),500,400)[0].entries.length,2);
for(const id of ['wuhan','fuzhou']){
  const city=JSON.parse(fs.readFileSync(__dirname+'/../content/'+id+'/city.json'));
  const atlas=JSON.parse(fs.readFileSync(__dirname+'/../web/atlas-'+id+'.json'));
  const points=city.events.filter(x=>!!x.geo);
  assert.ok(points.length);
  for(const [w,h] of [[330,310],[800,480]]){
    const b=fit(points,w,h), pins=groups(points,b,w,h);
    const svg=basemap(atlas,b,w,h,pins);
    assert.match(svg,/<path /);assert.match(svg,/<text /);
    assert.ok(svg.includes('#a7dbea') && svg.includes('label-'));
    assert.doesNotMatch(svg,/NaN|Infinity|http:|https:|<image/);
    assert.equal(pins.flatMap(g=>g.entries).length,points.length);
    assert.ok(pins.every(p=>p.x>=25&&p.x<w-25&&p.y>=25&&p.y<h-25));
  }
}
console.log('Map projection, grouping and mobile bounds passed.');
