"use client";

import { ChevronDown, Settings } from "lucide-react";
import type { FreshArticle } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { visualLabels } from "@/lib/analysis/visual-labels";
import { formatNumber } from "@/lib/format";

export function VisualTechnicalDetails({ article }: { article: FreshArticle }) {
  const { messages: m, locale } = useI18n();
  const v = article.visual, labels = visualLabels(m), unknown = m.wsNotRecorded;
  const number = (value: number | undefined, digits = 3) => typeof value === "number"
    ? new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value) : unknown;
  const scores = (values: Record<string, number> | undefined, names: Record<string, string>, ranking = false) =>
    values && Object.keys(values).length ? <ol className="ws-scores" tabIndex={0}>{Object.entries(values).sort((a, b) => b[1] - a[1]).map(([key, value], i) =>
      <li key={key}><span>{ranking ? `${m.wsRank} ${formatNumber(i + 1, locale)} · ` : ""}{names[key] ?? m.wsUnknown}</span><bdi dir="ltr">{number(value)}</bdi></li>)}</ol> : unknown;
  const source = v?.image_source || article.image_source || "";
  const provenance = source.startsWith("rss_") ? m.cvImageFeed : source.startsWith("search_") ? m.cvImageSearch : source === "publisher_metadata" ? m.cvImagePublisher : m.cvImageUnknown;
  const policy = v?.decision_policy;
  const prep = v?.preprocessing;
  const timingNames: Record<string, string> = { load_seconds: m.wsModelLoad, preprocessing_seconds: m.wsPreprocessing, inference_seconds: m.wsInference, face_seconds: m.wsFaceTime };
  const rows: { label: string; content: React.ReactNode }[] = [
    { label: m.wsRecordedModel, content: <><bdi dir="ltr">{v?.model_info?.name || unknown}</bdi><small className="ws-meta-line"><bdi dir="ltr">{v?.model_version || unknown}</bdi></small></> },
    { label: m.wsExecution, content: v?.model_info?.runtime ? <bdi dir="ltr">{v.model_info.runtime} {v.model_info.runtime_version} · {v.model_info.precision?.toUpperCase()} · {v.model_info.device}</bdi> : unknown },
    { label: m.wsSentimentScores, content: scores(v?.similarities, labels.tones, true) },
    { label: m.wsThemeScores, content: scores(v?.theme_scores, labels.themes) },
    { label: m.wsSceneScores, content: scores(v?.scene_scores, labels.scenes) },
    { label: m.wsThresholds, content: policy ? <>
      <p>{m.wsTone}: <bdi>{number(policy.sentiment_margin)}</bdi></p>
      <p>{m.wsThemes}: <bdi>{number(policy.theme_threshold)}</bdi> · <bdi>{number(policy.theme_margin)}</bdi></p>
      <p>{m.wsScene}: <bdi>{number(policy.scene_threshold)}</bdi> · <bdi>{number(policy.scene_margin)}</bdi></p>
      <small>{m.wsThresholdExplanation}</small>
    </> : unknown },
    { label: m.wsImageType, content: <>{labels.types[v?.image_type ?? ""] || unknown}<small className="ws-meta-line">{v?.suitable === true ? m.wsSuitable : v?.suitable === false ? m.wsUnsuitable : m.wsUnknown}</small>{scores(v?.image_type_scores, labels.types)}</> },
    { label: m.wsFaceModel, content: v?.face_detector?.name ? <>
      <bdi dir="ltr">{v.face_detector.name} · OpenCV {v.face_detector.opencv_version || unknown}</bdi>
      <p>{m.wsFaces}: {v.face_status === "success" && v.face_count != null ? formatNumber(v.face_count, locale) : unknown}</p>
      <small className="ws-meta-line"><bdi dir="ltr">{v.face_detector.cascade}</bdi></small>
      <small>{m.wsFaceParameters}: <bdi dir="ltr">{number(v.face_detector.scale_factor)} / {number(v.face_detector.min_neighbors)} / {v.face_detector.min_size?.join(" × ") || unknown}</bdi></small>
      <small className="ws-meta-line">{m.wsFaceCandidates}: {number(v.face_detector.raw_detection_count)} · {m.wsEyeCheck}: {v.face_detector.weak_detection_eye_check == null ? unknown : v.face_detector.weak_detection_eye_check ? m.wsEnabled : m.wsDisabled}</small>
    </> : unknown },
    { label: m.wsImageInfo, content: v?.validation?.width ? <bdi dir="ltr">{v.validation.width} × {v.validation.height} · {v.validation.format}</bdi> : unknown },
    { label: m.wsProvenance, content: <>{provenance}{article.main_image_url ? <a className="ws-source-url" href={article.main_image_url} target="_blank" rel="noreferrer noopener"><bdi dir="ltr">{article.main_image_url}</bdi></a> : null}</> },
    { label: m.wsPreprocessing, content: prep?.mode ? <>
      <p>{prep.mode === "center_crop" ? m.wsCenterCrop : m.wsLetterbox} · <bdi dir="ltr">{prep.input_size?.join(" × ")}</bdi></p>
      <p>{m.wsRetainedFrame}: <bdi>{typeof prep.retained_fraction === "number" ? `${number(prep.retained_fraction * 100, 1)}%` : unknown}</bdi></p>
      <small className="ws-meta-line">{prep.interpolation === "bicubic" ? m.wsBicubic : unknown} · {m.wsMean}: <bdi dir="ltr">{prep.mean?.join(", ")}</bdi> · {m.wsStd}: <bdi dir="ltr">{prep.std?.join(", ")}</bdi></small>
    </> : unknown },
    { label: m.wsTiming, content: v?.timings && Object.keys(v.timings).length ? <>
      {Object.entries(timingNames).map(([key, label]) => <p key={key}>{label}: <bdi>{number(v.timings?.[key])}</bdi> {m.wsSeconds}</p>)}
      {typeof v.metrics?.total_seconds === "number" ? <p>{m.wsWorkerTime}: <bdi>{number(v.metrics.total_seconds)}</bdi> {m.wsSeconds}</p> : null}
      {typeof v.metrics?.request_seconds === "number" ? <p>{m.wsRequestTime}: <bdi>{number(v.metrics.request_seconds)}</bdi> {m.wsSeconds}</p> : null}
      <small>{m.wsTimingNote}</small>
    </> : unknown },
    { label: m.wsCache, content: v?.status === "cached" ? <span className="ws-cache-badge">{m.cvCached}</span> : v?.status === "analyzed" ? m.wsFreshResult : m.wsNotAnalyzed },
    { label: m.wsValidation, content: <>{v?.validation?.status === "valid" ? m.wsValid : m.wsInvalid}{v?.validation?.flags?.length ? <small className="ws-meta-line">{v.validation.flags.map(flag => flag === "low_resolution" ? m.cvLowResolution : flag === "low_detail" ? m.cvLowDetail : flag === "first_frame_only" ? m.cvFirstFrame : m.wsUnknown).join(" · ")}</small> : null}</> },
    { label: m.wsPromptVersion, content: <bdi dir="ltr">{v?.model_info?.prompt_version || unknown}</bdi> },
  ];
  return <details className="ws-technical" data-testid="workspace-technical">
    <summary><Settings size={22} /><span>{m.wsTechnical}</span><ChevronDown className="ws-chevron" size={22} /></summary>
    <p className="ws-technical-note">{m.cvScoreNote}</p>
    <dl>{rows.map(row => <div className="ws-technical-row" key={row.label}><dt>{row.label}</dt><dd>{row.content}</dd></div>)}</dl>
  </details>;
}
