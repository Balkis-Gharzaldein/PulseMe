import { formatMessage, type Messages } from "@/lib/i18n/dictionary";
import type { FreshArticle } from "@/lib/api/types";
import { visualContext } from "./visual-context";

export function visualLabels(m: Messages) {
  return {
    tones: { positive: m.nlpPositive, neutral: m.nlpNeutral, negative: m.nlpNegative } as Record<string, string>,
    themes: { celebration: m.cvCelebration, destruction: m.cvDestruction, conflict: m.cvConflict, protest: m.cvProtest, calm: m.cvCalm, disaster: m.cvDisaster, health_medicine: m.cvHealthMedicine, professional_work: m.cvProfessionalWork, agriculture: m.cvAgriculture, education_research: m.cvEducationResearch, sports: m.cvSports } as Record<string, string>,
    scenes: { scene_laboratory: m.wsSceneLab, scene_healthcare: m.wsSceneHealth, scene_workplace: m.wsSceneWork, scene_gathering: m.wsSceneGathering, scene_nature: m.wsSceneNature, scene_disaster: m.wsSceneDisaster, scene_urban: m.wsSceneUrban, scene_sports: m.wsSceneSports, scene_agriculture: m.wsSceneAgriculture, scene_transport: m.wsSceneTransport } as Record<string, string>,
    types: { photo: m.cvPhoto, graphic: m.cvGraphic, product: m.cvProduct, logo: m.cvLogo, placeholder: m.cvPlaceholder } as Record<string, string>,
    topics: { food_testing: m.wsTopicFood, research: m.wsTopicResearch, healthcare: m.wsTopicHealth, workplace: m.wsTopicWork, agriculture: m.wsTopicAgriculture, protest: m.wsTopicProtest, disaster: m.wsTopicDisaster, sports: m.wsTopicSports } as Record<string, string>,
  };
}

export function imageNarrative(article: FreshArticle, m: Messages) {
  const context = visualContext(article), labels = visualLabels(m);
  const narrativeTones: Record<string, string> = { positive: m.wsTonePositive, neutral: m.wsToneNeutral, negative: m.wsToneNegative };
  const templates = { pending: m.wsNarrativePending, unavailable: m.wsNarrativeUnavailable,
    unsuitable: m.wsNarrativeUnsuitable, scene_link: m.wsNarrativeSceneLink,
    theme_link: m.wsNarrativeThemeLink, scene: m.wsNarrativeScene,
    graphic: m.wsNarrativeGraphic, tone: context.sameTone ? m.wsNarrativeSameTone : m.wsNarrativeTone,
    uncertain: m.wsNarrativeUncertain };
  const main = formatMessage(templates[context.kind], {
    scene: labels.scenes[context.scene ?? ""] ?? m.wsUnknown,
    theme: labels.themes[context.theme ?? ""] ?? m.wsUnknown,
    topic: labels.topics[context.topic ?? ""] ?? m.wsUnknown,
    tone: narrativeTones[context.tone ?? ""] ?? m.wsUnknown,
  });
  return context.contrast ? `${main} ${formatMessage(m.wsNarrativeContrast, {
    text: narrativeTones[context.contrast.text], visual: narrativeTones[context.contrast.visual],
  })}` : main;
}

export function visualStatusKey(article: FreshArticle) {
  const v = article.visual, reason = v?.reason ?? "";
  if (!article.main_image_url) return "cvMissing";
  if (!v?.image_key) return "cvRefresh";
  if (v.status === "stale") return "wsStale";
  if (reason === "memory_pressure") return "resourceMemory";
  if (reason.includes("models_missing") || reason.includes("dependencies_missing") || reason === "vision_disabled") return "cvSetup";
  if (["inference_busy", "model_release_pending"].includes(reason)) return "cvBusy";
  if (reason === "vision_timeout") return "cvTimeout";
  if (/image_http_(401|403|451)/.test(reason)) return "cvRestricted";
  if (/image_http_(404|410)/.test(reason)) return "cvBroken";
  if (v.status === "invalid") return "cvInvalid";
  if (["failed", "unavailable"].includes(v.status)) return "cvUnavailable";
  if (v.status === "cached") return "cvCached";
  if (v.status === "analyzed") return "cvReady";
  if (v.status === "validated") return "cvValidated";
  return "cvPending";
}
