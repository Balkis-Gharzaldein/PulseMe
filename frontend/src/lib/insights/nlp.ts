import type { EntityGroup, FreshArticle } from "@/lib/api/types";

export const SENTIMENT_LABELS = ["positive", "neutral", "negative"] as const;
export const ENTITY_TYPES = ["PER", "ORG", "LOC", "MISC"] as const;
const READY = new Set(["success", "analyzed", "cached", "partial"]);

export function sentimentReady(article: FreshArticle): boolean {
  const analysis = article.analysis;
  return Boolean(analysis && READY.has(analysis.status) && analysis.sentiment && !analysis.task_errors?.sentiment);
}

export function nerReady(article: FreshArticle): boolean {
  const analysis = article.analysis;
  return Boolean(analysis && READY.has(analysis.status) && !analysis.task_errors?.ner);
}

export function analysisCoverage(articles: FreshArticle[]) {
  const counts = { complete: 0, partial: 0, pending: 0, skipped: 0, failed: 0 };
  for (const article of articles) {
    const status = article.analysis?.status;
    if (status === "skipped") counts.skipped++;
    else if (status === "failed") counts.failed++;
    else if (status === "partial") counts.partial++;
    else if (status && READY.has(status)) counts.complete++;
    else counts.pending++; // Includes stale, busy, unavailable and unanalysed live results.
  }
  return counts;
}

export function topEntities(articles: FreshArticle[]) {
  const byType = Object.fromEntries(ENTITY_TYPES.map(type => [type, new Map<string,
    Omit<EntityGroup, "mentions"> & { mentions: number; articleKeys: Set<string> }>()])) as Record<
      EntityGroup["label"], Map<string, Omit<EntityGroup, "mentions"> & { mentions: number; articleKeys: Set<string> }>>;
  const seenArticles = new Set<string>();
  articles.forEach((article, index) => {
    const articleKey = article.canonical_url || String(article.id ?? index);
    if (!nerReady(article) || seenArticles.has(articleKey)) return;
    seenArticles.add(articleKey);
    for (const entity of article.analysis?.entity_groups ?? []) {
      const bucket = byType[entity.label];
      const old = bucket.get(entity.normalized_text);
      if (old) {
        old.mentions += entity.mention_count;
        old.articleKeys.add(articleKey);
      } else bucket.set(entity.normalized_text, { ...entity, mentions: entity.mention_count, articleKeys: new Set([articleKey]) });
    }
  });
  return Object.fromEntries(ENTITY_TYPES.map(type => [type,
    [...byType[type].values()].map(({ articleKeys, ...entity }) => ({ ...entity, articles: articleKeys.size }))
      .sort((a, b) => b.mentions - a.mentions || b.articles - a.articles || a.text.localeCompare(b.text))
      .slice(0, 8),
  ])) as Record<EntityGroup["label"], (Omit<EntityGroup, "mentions"> & { mentions: number; articles: number })[]>;
}
