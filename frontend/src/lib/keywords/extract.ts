import { normalizeArabic, truncate } from "@/lib/text/arabic";
import { STOPWORDS } from "@/lib/text/stopwords";

export interface RankedTerm {
  term: string;
  count: number;
  score: number;
  isBigram: boolean;
}

interface Token {
  display: string;
  key: string;
  usable: boolean;
  segment: number;
}

const TOKEN_PATTERN = /[\p{L}\p{N}][\p{L}\p{M}\p{N}]*(?:[-’'][\p{L}\p{M}\p{N}]+)*/gu;
const PHRASE_HEADS = new Set(["المملكة", "الولايات", "وزارة", "جامعة", "مجلس", "منظمة", "وكالة", "هيئة", "بنك"].map(normalizeArabic));

function tokenize(input: string): Token[] {
  let previousEnd = 0;
  let segment = 0;
  const text = input.normalize("NFC");
  return [...text.matchAll(TOKEN_PATTERN)].map((match) => {
      const token = match[0];
      const gap = text.slice(previousEnd, match.index);
      if (/[^\t ]/u.test(gap)) segment++;
      previousEnd = match.index + token.length;
      const key = normalizeArabic(token);
      const stopKey = key.replace(/^[وف](?=.{2,})/u, "");
      const usable =
        (key.length >= 3 || /^[A-Z][A-Z0-9]+$/.test(token)) &&
        !/^\d+$/.test(key) &&
        !STOPWORDS.has(key) &&
        !STOPWORDS.has(stopKey) &&
        /[\p{L}]/u.test(token);
      return { display: token, key, usable, segment };
    });
}

function pushTerm(
  bucket: Map<string, RankedTerm>,
  term: string,
  key: string,
  isBigram: boolean,
) {
  const existing = bucket.get(key);
  if (existing) {
    existing.count += 1;
    existing.score = scoreTerm(existing.count, term, isBigram);
    return;
  }
  bucket.set(key, {
    term,
    count: 1,
    score: scoreTerm(1, term, isBigram),
    isBigram,
  });
}

function scoreTerm(count: number, term: string, isBigram: boolean): number {
  return (
    count * 2 +
    Math.min(term.length, 24) / 24 +
    (isBigram ? 0.9 : 0)
  );
}

export function rankTerms(input: string, limit = 10): RankedTerm[] {
  const tokens = tokenize(input);
  const bucket = new Map<string, RankedTerm>();

  for (const token of tokens) {
    if (token.usable) {
      pushTerm(bucket, token.display, token.key, false);
    }
  }

  for (let index = 0; index < tokens.length - 1; index += 1) {
    for (const size of [2, 3]) {
      const phrase = tokens.slice(index, index + size);
      if (phrase.length === size && new Set(phrase.map(token => token.key)).size === size && phrase.every(token => token.usable && token.segment === phrase[0].segment)) {
        pushTerm(bucket, phrase.map(t => t.display).join(" "), phrase.map(t => t.key).join(" "), true);
      }
    }
  }

  // Do not repeat a phrase and its components when all occurrences are in that phrase.
  const entries = [...bucket.entries()].filter(([key, term]) => key.split(" ").length < 3 || term.count > 1 || PHRASE_HEADS.has(key.split(" ")[0]));
  const phraseCounts = new Map<string, number>();
  for (const [key, term] of entries) {
    const parts = key.split(" ");
    for (let size = 1; size < parts.length; size++) for (let index = 0; index + size <= parts.length; index++) {
      const component = parts.slice(index, index + size).join(" ");
      phraseCounts.set(component, Math.max(phraseCounts.get(component) ?? 0, term.count));
    }
  }
  return entries.filter(([key, term]) => (phraseCounts.get(key) ?? 0) < term.count).map(([, term]) => term)
    .sort(
      (a, b) =>
        b.score - a.score ||
        b.count - a.count ||
        b.term.length - a.term.length,
    )
    .slice(0, limit);
}

export function topTerms(input: string, limit = 8): RankedTerm[] {
  return rankTerms(input, limit);
}

export function extractKeywords(input: string): string[] {
  const phrase = input.replace(/\s+/g, " ").trim();
  if (!phrase) {
    return [];
  }

  const stripped = phrase.replace(/[؟?.,،;؛:!]+$/g, "").trim();
  // Preserve the topic instead of turning a specific question into broad OR words.
  // The backend handles topic terms versus an explicitly selected exact phrase.
  return stripped ? [truncate(stripped, 200)] : [];
}
