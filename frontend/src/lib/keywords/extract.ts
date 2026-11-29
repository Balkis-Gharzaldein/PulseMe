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
}

const TOKEN_SPLIT = /[^\p{L}\p{N}]+/u;

function tokenize(input: string): Token[] {
  return input
    .split(TOKEN_SPLIT)
    .map((token) => token.trim())
    .filter(Boolean)
    .map((token) => {
      const key = normalizeArabic(token);
      const usable =
        key.length >= 3 &&
        !/^\d+$/.test(key) &&
        !STOPWORDS.has(key) &&
        /[\p{L}]/u.test(token);
      return { display: token, key, usable };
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
    const left = tokens[index];
    const right = tokens[index + 1];
    if (left.usable && right.usable) {
      pushTerm(
        bucket,
        `${left.display} ${right.display}`,
        `${left.key} ${right.key}`,
        true,
      );
    }
  }

  return [...bucket.values()]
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
