const test=require('node:test'), assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {transformSync}=require('next/dist/build/swc');
const root=path.resolve(__dirname,'../src'),cache=new Map();
function load(file){if(cache.has(file))return cache.get(file).exports;const module={exports:{}};cache.set(file,module);
const code=transformSync(fs.readFileSync(file,'utf8'),{filename:file,jsc:{parser:{syntax:'typescript'},target:'es2022'},module:{type:'commonjs'}}).code;
new Function('require','module','exports',code)(name=>load(name.startsWith('@/')?path.join(root,name.slice(2)+'.ts'):path.resolve(path.dirname(file),name+'.ts')),module,module.exports);return module.exports;}
const {visualContext}=load(path.join(root,'lib/analysis/visual-context.ts'));
const {imageNarrative}=load(path.join(root,'lib/analysis/visual-labels.ts'));
const {dictionaries}=load(path.join(root,'lib/i18n/dictionary.ts'));
const base={title:'إجراء تحاليل معملية لفحص عينات الأعلاف',excerpt:'فحص عينات رقابية وسلامة الغذاء',visual:{status:'analyzed',suitable:true,image_type:'photo',scene:'scene_laboratory',themes:['health_medicine'],sentiment:'neutral'}};

test('laboratory context is linked only to supported article testing context',()=>{
  assert.equal(visualContext(base).kind,'scene_link');
  const related=imageNarrative(base,dictionaries.en);
  const other=imageNarrative({...base,title:'A market update',excerpt:''},dictionaries.en);
  assert.match(related,/testing and food safety/);assert.notEqual(related,other);
  assert.equal(visualContext({...base,title:'A market update',excerpt:''}).kind,'scene');
});
test('headline alone cannot invent a laboratory, team or seven people',()=>{
  const a={...base,visual:{...base.visual,scene:null,themes:[],sentiment:null}};
  const text=imageNarrative(a,dictionaries.en);
  assert.equal(visualContext(a).kind,'uncertain');assert.doesNotMatch(text,/laboratory|specialists|seven|7/);
});
test('one result produces fully localized prose without changing data',()=>{
  const original=JSON.stringify(base),en=imageNarrative(base,dictionaries.en),ar=imageNarrative(base,dictionaries.ar);
  assert.notEqual(en,ar);assert.doesNotMatch(en,/[\u0600-\u06ff]/);assert.match(ar,/[\u0600-\u06ff]/);assert.equal(JSON.stringify(base),original);
});
test('known tone without a known scene is not described as unknown tone',()=>{
  const a={...base,title:'A market update',excerpt:'',visual:{...base.visual,scene:null,themes:[]}};
  assert.equal(visualContext(a).kind,'tone');assert.match(imageNarrative(a,dictionaries.en),/neutral visual tone/);
});
test('failed/pending/unsuitable results never get scene assertions',()=>{
  assert.equal(visualContext({...base,visual:{...base.visual,status:'pending'}}).kind,'pending');
  assert.equal(visualContext({...base,visual:{...base.visual,status:'failed'}}).kind,'unavailable');
  assert.equal(visualContext({...base,visual:{...base.visual,suitable:false}}).kind,'unsuitable');
});
test('Arabic article forms link a supported disaster scene without editing original text',()=>{
  const article={...base,title:'الحرائق تهدد الغابات',excerpt:'',visual:{...base.visual,scene:'scene_disaster',themes:['disaster']}};
  assert.equal(visualContext(article).kind,'scene_link');
  assert.equal(visualContext(article).topic,'disaster');
  assert.equal(article.title,'الحرائق تهدد الغابات');
});
