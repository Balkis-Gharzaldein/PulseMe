import { normalizeArabic } from "@/lib/text/arabic";

const CURATED: Record<string, string[]> = {
  "الذكاء الاصطناعي": [
    "الذكاء الصناعي",
    "AI",
    "artificial intelligence",
    "تطبيقات الذكاء الاصطناعي",
  ],
  "الذكاء الصناعي": ["الذكاء الاصطناعي", "AI", "artificial intelligence"],
  ai: ["الذكاء الاصطناعي", "artificial intelligence", "الذكاء الصناعي"],
  "artificial intelligence": [
    "AI",
    "الذكاء الاصطناعي",
    "الذكاء الصناعي",
  ],
};

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function containsTerm(haystack: string, term: string): boolean {
  if (/^[a-z0-9 ]+$/.test(term)) {
    return new RegExp(
      `(^|[^a-z0-9])${escapeRegExp(term)}([^a-z0-9]|$)`,
    ).test(haystack);
  }
  return haystack.includes(term);
}

function variants(input: string): string[] {
  const result: string[] = [];
  if (/^ال/.test(input) && input.length > 4) {
    result.push(input.replace(/^ال/, "").trim());
  }
  return result;
}

export function suggestRelated(
  input: string,
  existing: string[],
  limit = 4,
): string[] {
  const clean = input.replace(/\s+/g, " ").trim();
  if (!clean) {
    return [];
  }

  const normalized = normalizeArabic(clean);
  const pool: string[] = [];

  for (const [key, suggestions] of Object.entries(CURATED)) {
    if (containsTerm(normalized, key)) {
      pool.push(...suggestions);
    }
  }
  pool.push(...variants(clean));

  const seen = new Set(existing.map((item) => normalizeArabic(item.trim())));
  const output: string[] = [];
  for (const candidate of pool) {
    const value = candidate.trim();
    const candidateKey = normalizeArabic(value);
    if (!candidateKey || seen.has(candidateKey)) {
      continue;
    }
    seen.add(candidateKey);
    output.push(value);
    if (output.length >= limit) {
      break;
    }
  }
  return output;
}
