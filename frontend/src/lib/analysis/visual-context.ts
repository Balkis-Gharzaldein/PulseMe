import type { FreshArticle } from "@/lib/api/types";
import { normalizeForMatch } from "@/lib/text/arabic";
import { sentimentReady } from "@/lib/insights/nlp";

// Evidence codes, not saved language-specific prose. Locale changes never call a model.
export type VisualContext = {
  kind: "pending" | "unavailable" | "unsuitable" | "scene_link" | "theme_link" | "scene" | "graphic" | "tone" | "uncertain";
  scene?: string; theme?: string; topic?: string; contrast?: { text: string; visual: string };
  tone?: string; sameTone?: boolean;
};

const TOPIC_SIGNALS: Record<string, string[]> = {
  food_testing: ["تحاليل معمليه", "تحليل معملي", "عينات رقابيه", "سلامه الغذاء", "food testing", "food safety", "feed testing"],
  research: ["مختبر", "معملي", "معمليه", "بحث علمي", "scientific research", "laboratory", "researchers"],
  healthcare: ["رعايه صحيه", "وزاره الصحه", "مستشفى", "المستشفيات", "medical", "healthcare", "hospital"],
  workplace: ["بيئه عمل", "فريق عمل", "الموظفين", "العاملين", "workplace", "employees", "professional team"],
  agriculture: ["الزراعه", "زراعيه", "الاعلاف", "المحاصيل", "agriculture", "farming", "crops"],
  protest: ["احتجاج", "مظاهره", "المتظاهرين", "protest", "demonstrators", "demonstration"],
  disaster: ["حرائق", "حريق", "فيضانات", "زلزال", "كارثه", "wildfire", "flood", "earthquake", "disaster"],
  sports: ["بطوله", "مباراه", "المنتخب", "تتويج", "championship", "football", "tournament", "victory"],
};
const SCENE_TOPICS: Record<string, string[]> = {
  scene_laboratory: ["food_testing", "research", "healthcare"],
  scene_healthcare: ["healthcare"], scene_workplace: ["workplace", "research"],
  scene_gathering: ["protest", "sports"], scene_disaster: ["disaster"],
  scene_agriculture: ["agriculture"], scene_sports: ["sports"],
};
const THEME_TOPICS: Record<string, string[]> = {
  health_medicine: ["food_testing", "healthcare", "research"],
  education_research: ["food_testing", "research"], professional_work: ["workplace"],
  agriculture: ["agriculture"], protest: ["protest"], destruction: ["disaster"],
  disaster: ["disaster"], sports: ["sports"],
};

function topicText(value: string) {
  // Topic matching only: accept common definite-article forms, never alter article/NER text.
  return normalizeForMatch(value).split(" ").map(token => token.replace(
    /^(?:وال|بال|فال|كال|لل|ال)(?=[\u0621-\u064a])/u, "")).join(" ");
}

export function visualContext(article: FreshArticle): VisualContext {
  const visual = article.visual;
  if (!visual || !["analyzed", "cached"].includes(visual.status)) {
    return { kind: ["failed", "invalid", "missing", "unavailable"].includes(visual?.status ?? "") ? "unavailable" : "pending" };
  }
  if (visual.suitable !== true) return { kind: "unsuitable" };
  const text = topicText(`${article.title}\n${article.excerpt || ""}`);
  const topics = new Set(Object.entries(TOPIC_SIGNALS).filter(([, terms]) => terms.some(term =>
    ` ${text} `.includes(` ${topicText(term)} `))).map(([key]) => key));
  let result: VisualContext;
  const sceneTopic = visual.scene && SCENE_TOPICS[visual.scene]?.find(topic => topics.has(topic));
  if (visual.scene && sceneTopic) result = { kind: "scene_link", scene: visual.scene, topic: sceneTopic };
  else {
    const linked = visual.themes.map(theme => ({ theme, topic: THEME_TOPICS[theme]?.find(topic => topics.has(topic)) })).find(value => value.topic);
    if (linked) result = { kind: "theme_link", theme: linked.theme, topic: linked.topic };
    else if (visual.scene) result = { kind: "scene", scene: visual.scene };
    else if (["graphic", "product"].includes(visual.image_type ?? "")) result = { kind: "graphic" };
    else if (visual.sentiment) result = { kind: "tone", tone: visual.sentiment,
      sameTone: sentimentReady(article) && article.analysis?.sentiment?.label === visual.sentiment };
    else result = { kind: "uncertain" };
  }
  if (sentimentReady(article) && visual.sentiment && article.analysis?.sentiment?.label !== visual.sentiment) {
    result.contrast = { text: article.analysis!.sentiment!.label, visual: visual.sentiment };
  }
  return result;
}
