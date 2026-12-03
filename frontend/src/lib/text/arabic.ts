const DIACRITICS = /[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]/g;
const TATWEEL = /\u0640/g;

export function stripDiacritics(value: string): string {
  return value.replace(DIACRITICS, "").replace(TATWEEL, "");
}

export function normalizeArabic(value: string): string {
  return stripDiacritics(value.normalize("NFKC"))
    .replace(/[أإآٱ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ؤ/g, "و")
    .replace(/ئ/g, "ي")
    .replace(/ة/g, "ه")
    .toLowerCase();
}

export function normalizeForMatch(value: string): string {
  return normalizeArabic(value)
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function words(value: string): string[] {
  const normalized = value
    .replace(/[\n\r\t]+/g, " ")
    .replace(/[«»"'“”‘’()\[\]{}<>/\\|]+/g, " ");
  return normalized.split(/\s+/).filter(Boolean);
}

export function wordCount(value: string): number {
  return words(value).length;
}

export function truncate(value: string, limit: number): string {
  const clean = value.trim();
  if (clean.length <= limit) {
    return clean;
  }
  return `${clean.slice(0, Math.max(0, limit - 1)).trimEnd()}…`;
}

export function languageKey(value: string | null | undefined): string {
  const clean = (value ?? "").trim().toLowerCase();
  if (clean.startsWith("ar")) {
    return "ar";
  }
  if (clean.startsWith("en")) {
    return "en";
  }
  return clean || "other";
}

export function articleText(parts: Array<string | null | undefined>): string {
  const seen = new Set<string>();
  return parts.filter((part): part is string => {
    if (!part?.trim()) return false;
    const key = part.normalize("NFC").replace(/\s+/gu, " ").trim();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).join("\n");
}
