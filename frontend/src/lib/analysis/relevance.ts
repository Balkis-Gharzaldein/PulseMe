import type { FreshArticle } from "@/lib/api/types";
import { normalizeForMatch } from "@/lib/text/arabic";

export type MatchedIn = "title" | "excerpt" | "content" | "none";

export interface RelevanceResult {
  score: number;
  matchedIn: MatchedIn;
}

export function articleKey(article: FreshArticle): string {
  return `${article.canonical_url}|${article.content_hash}`;
}

export function scoreArticle(
  article: FreshArticle,
  keywords: string[],
): RelevanceResult {
  if (article.relevance_score !== undefined && article.matched_in !== undefined) {
    return { score: article.relevance_score, matchedIn: article.matched_in };
  }
  const fields = {
    title: normalizeForMatch(article.title),
    excerpt: normalizeForMatch(article.excerpt ?? ""),
    content: normalizeForMatch(article.content ?? ""),
  };

  let score = 0;
  let matchedIn: MatchedIn = "none";

  for (const keyword of keywords) {
    const needle = normalizeForMatch(keyword);
    if (!needle) {
      continue;
    }
    if (fields.title.includes(needle)) {
      score += 6;
      matchedIn = "title";
    } else if (fields.excerpt.includes(needle)) {
      score += 3;
      if (matchedIn === "none") {
        matchedIn = "excerpt";
      }
    } else if (fields.content.includes(needle)) {
      score += 1;
      if (matchedIn === "none") {
        matchedIn = "content";
      }
    }
  }

  const published = article.published_at
    ? Date.parse(article.published_at)
    : Number.NaN;
  if (!Number.isNaN(published)) {
    const ageDays = Math.max(0, (Date.now() - published) / 86_400_000);
    score += Math.max(0, 2 - ageDays / 7);
  }

  return { score: Math.round(score * 100) / 100, matchedIn };
}
