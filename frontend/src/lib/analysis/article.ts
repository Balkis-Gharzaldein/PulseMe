import type { FreshArticle } from "@/lib/api/types";
import { topTerms, type RankedTerm } from "@/lib/keywords/extract";
import { articleText, truncate, wordCount } from "@/lib/text/arabic";

export interface ArticleAnalysis {
  summary: string;
  readingMinutes: number;
  keyTerms: RankedTerm[];
}

function buildSummary(article: FreshArticle): string {
  const source = (article.excerpt ?? "").trim() || (article.content ?? "").trim();
  if (!source) {
    return "";
  }

  const sentences = source
    .split(/(?<=[.!?؟])\s+|\n+/u)
    .map((sentence) => sentence.replace(/\s+/g, " ").trim())
    .filter(Boolean);

  let summary = "";
  for (const sentence of sentences) {
    const candidate = summary ? `${summary} ${sentence}` : sentence;
    if (summary && candidate.length > 340) {
      break;
    }
    summary = candidate;
    if (summary.length >= 240) {
      break;
    }
  }

  return truncate(summary || source, 360);
}

export function analyzeArticle(article: FreshArticle): ArticleAnalysis {
  const text = articleText([article.title, article.excerpt, article.content]);
  const totalWords = wordCount(text);

  return {
    summary: buildSummary(article),
    readingMinutes: Math.max(1, Math.ceil(totalWords / 200)),
    keyTerms: topTerms(text, 6),
  };
}
