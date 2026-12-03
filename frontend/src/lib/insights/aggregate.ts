import type { ContentType, FreshArticle, SourceType } from "@/lib/api/types";
import { topTerms, type RankedTerm } from "@/lib/keywords/extract";
import { CONTENT_TYPE_ORDER, SOURCE_TYPE_ORDER } from "@/lib/sources";
import { articleText, languageKey } from "@/lib/text/arabic";

export interface CountEntry<T extends string> {
  key: T;
  count: number;
}

export interface TimelinePoint {
  date: string;
  count: number;
}

export interface InsightsData {
  total: number;
  sourceMix: CountEntry<SourceType>[];
  languageMix: CountEntry<string>[];
  contentMix: CountEntry<ContentType>[];
  timeline: TimelinePoint[];
  topTerms: RankedTerm[];
  dated: number;
  reportedDates: number;
  estimatedDates: number;
  unknownDates: number;
}

function countBy<T extends string>(
  values: T[],
  order: readonly T[],
): CountEntry<T>[] {
  const counts = new Map<T, number>();
  for (const value of values) {
    counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  return [...counts.entries()]
    .map(([key, count]) => ({ key, count }))
    .sort((a, b) => {
      const orderA = order.indexOf(a.key);
      const orderB = order.indexOf(b.key);
      const rankA = orderA === -1 ? order.length : orderA;
      const rankB = orderB === -1 ? order.length : orderB;
      return rankA - rankB || b.count - a.count;
    });
}

export function buildInsights(articles: FreshArticle[], includeEstimatedDates = false): InsightsData {
  const sourceValues = articles
    .map((article) => article.source_type)
    .filter((value): value is SourceType => Boolean(value));

  const languageValues = articles.map((article) => languageKey(article.language));
  const contentValues = articles
    .map((article) => article.content_type)
    .filter((value): value is ContentType => Boolean(value));

  const timelineMap = new Map<string, number>();
  let dated = 0;
  let reportedDates = 0;
  let estimatedDates = 0;
  for (const article of articles) {
    if (!article.published_at) {
      continue;
    }
    const parsed = new Date(article.published_at);
    if (Number.isNaN(parsed.getTime())) {
      continue;
    }
    const date = parsed.toISOString().slice(0, 10);
    dated += 1;
    if (article.date_is_estimated) estimatedDates += 1;
    else reportedDates += 1;
    if (article.date_is_estimated && !includeEstimatedDates) continue;
    timelineMap.set(date, (timelineMap.get(date) ?? 0) + 1);
  }

  const timeline = [...timelineMap.entries()]
    .map(([date, count]) => ({ date, count }))
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(-14);

  const corpus = articles
    .map((article) => articleText([article.title, article.excerpt]))
    .join("\n\n");

  return {
    total: articles.length,
    sourceMix: countBy(sourceValues, SOURCE_TYPE_ORDER),
    languageMix: countBy(languageValues, ["ar", "en"]),
    contentMix: countBy(contentValues, CONTENT_TYPE_ORDER),
    timeline,
    topTerms: topTerms(corpus, 10),
    dated,
    reportedDates,
    estimatedDates,
    unknownDates: articles.length - dated,
  };
}
