import type { FreshArticle } from "@/lib/api/types";
import { sentimentReady, SENTIMENT_LABELS } from "./nlp";

export const VISUAL_THEMES = ["celebration", "destruction", "conflict", "protest", "calm", "disaster", "health_medicine", "professional_work", "agriculture", "education_research", "sports"] as const;
export function visualReady(article: FreshArticle) {
  return ["analyzed", "cached"].includes(article.visual?.status ?? "");
}

export function visualInsights(articles: FreshArticle[]) {
  const publishers = new Map<string, { name: string; total: number; available: number; valid: number; analyzed: number }>();
  const unique = new Map<string, FreshArticle>();
  const knownHashes = new Map(articles.filter(a => a.main_image_url && a.visual?.image_hash)
    .map(a => [a.main_image_url!, a.visual!.image_hash!]));
  const comparison = Object.fromEntries(SENTIMENT_LABELS.map(label => [label,
    Object.fromEntries(SENTIMENT_LABELS.map(visual => [visual, 0]))])) as Record<string, Record<string, number>>;
  let paired = 0, matching = 0;
  for (const article of articles) {
    const publisher = publishers.get(article.source_name) ?? { name: article.source_name, total: 0, available: 0, valid: 0, analyzed: 0 };
    publisher.total++;
    if (article.main_image_url) {
      publisher.available++;
      const key = article.visual?.image_hash || knownHashes.get(article.main_image_url) || article.main_image_url;
      if (!unique.has(key) || visualReady(article)) unique.set(key, article);
    }
    if (article.visual?.validation?.status === "valid") publisher.valid++;
    if (visualReady(article)) publisher.analyzed++;
    publishers.set(article.source_name, publisher);
    if (sentimentReady(article) && visualReady(article) && article.visual?.suitable === true && article.visual.sentiment) {
      const text = article.analysis!.sentiment!.label, visual = article.visual.sentiment;
      comparison[text][visual]++;
      paired++;
      if (text === visual) matching++;
    }
  }
  const sentiment = { positive: 0, neutral: 0, negative: 0 };
  const themes = Object.fromEntries(VISUAL_THEMES.map(theme => [theme, 0]));
  const faces = { zero: 0, one: 0, multiple: 0, detected: 0, images: 0 };
  let analyzed = 0, uncertain = 0, unsuitable = 0;
  for (const article of unique.values()) {
    if (!visualReady(article)) continue;
    analyzed++;
    const visual = article.visual!;
    if (visual.suitable !== true) unsuitable++;
    else if (visual.sentiment) sentiment[visual.sentiment]++;
    else uncertain++;
    if (visual.suitable === true) for (const theme of visual.themes) {
      if (theme in themes) themes[theme]++;
    }
    if (visual.face_status === "success" && visual.face_count != null) {
      faces.images++;
      faces.detected += visual.face_count;
      faces[visual.face_count === 0 ? "zero" : visual.face_count === 1 ? "one" : "multiple"]++;
    }
  }
  return { publishers: [...publishers.values()], uniqueImages: unique.size, analyzed,
    sentiment, themes, faces, paired, matching, comparison, uncertain, unsuitable };
}
