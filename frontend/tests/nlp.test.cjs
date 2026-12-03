// Run trusted, pure TS helpers with Next's existing SWC compiler; no new dependency.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { transformSync } = require('next/dist/build/swc');
const root = path.resolve(__dirname, '..');
const cache = new Map();
function load(relative) {
  const filename = path.isAbsolute(relative) ? relative : path.join(root, 'src', relative);
  if (cache.has(filename)) return cache.get(filename).exports;
  const module = { exports: {} };
  cache.set(filename, module);
  const code = transformSync(fs.readFileSync(filename, 'utf8'), {
    filename, jsc: { parser: { syntax: 'typescript' }, target: 'es2022' },
    module: { type: 'commonjs' },
  }).code;
  const localRequire = request => request.startsWith('.')
    ? load(path.resolve(path.dirname(filename), request + '.ts'))
    : request.startsWith('@/') ? load(request.slice(2) + '.ts') : require(request);
  new Function('require', 'module', 'exports', code)(localRequire, module, module.exports);
  return module.exports;
}
const { rankTerms } = load('lib/keywords/extract.ts');
const { normalizeArabic, articleText } = load('lib/text/arabic.ts');
const { analysisCoverage, sentimentReady, nerReady, topEntities } = load('lib/insights/nlp.ts');

test('Arabic marks stay within words and meaningful expressions are deduplicated', () => {
  const terms = rankTerms('الذَّكاءُ الاصْطناعيُ\nالذكاء الاصطناعي', 20);
  assert.equal(terms.length, 1);
  assert.equal(normalizeArabic(terms[0].term), 'الذكاء الاصطناعي');
  assert.equal(terms[0].count, 2);
});

test('stopwords and punctuation/article boundaries cannot manufacture phrases', () => {
  const terms = rankTerms('القاهرة.\nإن يا قال من في وفي وقالت\nالرياض', 20);
  assert.deepEqual(terms.map(t => t.term).sort(), ['القاهرة', 'الرياض'].sort());
  assert.equal(rankTerms('تقنية تقنية', 20).some(t => t.term === 'تقنية تقنية'), false);
});

test('Arabic multi-word names and short uppercase acronyms are preserved', () => {
  assert.equal(rankTerms('المملكة العربية السعودية', 20)[0].term, 'المملكة العربية السعودية');
  assert.equal(rankTerms('جامعة القاهرة', 20)[0].term, 'جامعة القاهرة');
  assert.equal(rankTerms('AI', 20)[0].term, 'AI');
  assert.equal(articleText(['عنوان الخبر', 'عنوان الخبر', 'نص آخر']), 'عنوان الخبر\nنص آخر');
});

test('deferred, unavailable, stale and missing analysis never count as NER coverage', () => {
  const statuses = ['success', 'partial', 'busy', 'unavailable', 'stale', 'pending', 'skipped', 'failed'];
  const articles = statuses.map((status, i) => ({ canonical_url: String(i), analysis: {
    status, sentiment: { label: 'neutral', confidence: .8 }, entities: [],
    task_errors: status === 'partial' ? { sentiment: 'inference_failed' } : {},
  } }));
  articles.push({ canonical_url: 'missing' });
  assert.deepEqual(analysisCoverage(articles), { complete: 1, partial: 1, pending: 5, skipped: 1, failed: 1 });
  assert.equal(articles.filter(sentimentReady).length, 1);
  assert.equal(articles.filter(nerReady).length, 2);
});

test('entity mention frequency is separate from unique article frequency', () => {
  const entity = { label: 'PER', text: 'محمد', normalized_text: 'محمد', confidence: .9, variants: ['محمد'] };
  const make = (url, mention_count) => ({ canonical_url: url, analysis: {
    status: 'cached', entities: [], entity_groups: [{ ...entity, mention_count }],
  } });
  const articles = [make('one', 3), make('two', 2), make('one', 3)];
  const result = topEntities(articles).PER;
  assert.equal(result.length, 1);
  assert.equal(result[0].mentions, 5);
  assert.equal(result[0].articles, 2);
});
