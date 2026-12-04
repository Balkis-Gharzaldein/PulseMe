const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { transformSync } = require('next/dist/build/swc');
const cache = new Map();
function load(file) {
  if (cache.has(file)) return cache.get(file).exports;
  const module = { exports:{} }; cache.set(file,module);
  const code = transformSync(fs.readFileSync(file,'utf8'), {filename:file,jsc:{parser:{syntax:'typescript'},target:'es2022'},module:{type:'commonjs'}}).code;
  new Function('require','module','exports',code)(name => load(path.resolve(path.dirname(file),name+'.ts')),module,module.exports);
  return module.exports;
}
const { visualInsights } = load(path.resolve(__dirname,'../src/lib/insights/vision.ts'));
const make = (url,extra={}) => ({canonical_url:url,source_name:'BBC',main_image_url:'https://cdn.example.com/one.jpg',
  analysis:{status:'success',sentiment:{label:'negative',confidence:.8}},
  visual:{status:'analyzed',image_hash:'same-bytes',validation:{status:'valid'},sentiment:'negative',suitable:true,face_count:0,face_status:'success',themes:['conflict']},...extra});

test('duplicate images count once, while article coverage and comparisons count articles',()=>{
  const data=visualInsights([make('one'),make('two')]);
  assert.equal(data.uniqueImages,1);assert.equal(data.analyzed,1);
  assert.equal(data.sentiment.negative,1);assert.equal(data.themes.conflict,1);
  assert.equal(data.faces.zero,1);assert.equal(data.faces.images,1);
  assert.equal(data.paired,2);assert.equal(data.matching,2);
  assert.equal(data.publishers[0].available,2);assert.equal(data.publishers[0].analyzed,2);
});

test('unknown face count is not zero and unanalysed images are not neutral',()=>{
  const first=make('one'); first.visual.face_status='failed';first.visual.face_count=null;
  const second=make('two',{main_image_url:'https://cdn.example.com/two.jpg',visual:{status:'pending',validation:{},themes:[]}});
  const data=visualInsights([first,second]);
  assert.equal(data.faces.images,0);assert.equal(data.faces.zero,0);
  assert.equal(data.analyzed,1);assert.equal(data.sentiment.neutral,0);
});

test('unsuitable and uncertain images do not enter agreement statistics',()=>{
  const first=make('one');first.visual.suitable=false;
  const second=make('two',{main_image_url:null,visual:{status:'missing',validation:{},themes:[]}});
  const data=visualInsights([first,second]);
  assert.equal(data.unsuitable,1);assert.equal(data.paired,0);
  assert.equal(data.sentiment.negative,0);assert.equal(data.publishers[0].available,1);
});

test('pending reference shares known image hash without inflating unique-image totals',()=>{
  const first=make('one');
  const second=make('two',{visual:{status:'pending',validation:{},themes:[]}});
  const data=visualInsights([second,first]);
  assert.equal(data.uniqueImages,1);assert.equal(data.analyzed,1);
});
