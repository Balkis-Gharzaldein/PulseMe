"use client";

import { useId, useMemo, useState } from "react";
import { ArrowLeft, BarChart3, BriefcaseBusiness, FileText, Flame, GraduationCap, Heart, ImageIcon, Info, Layers, Leaf, Smile, Sparkles, Sprout, Tags, Trophy, Users } from "lucide-react";
import type { FreshArticle } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatDate, formatNumber } from "@/lib/format";
import { analyzeArticle } from "@/lib/analysis/article";
import { imageNarrative, visualLabels, visualStatusKey } from "@/lib/analysis/visual-labels";
import { publisherColor, publisherInitial } from "@/lib/sources";
import { VisualTechnicalDetails } from "./VisualTechnicalDetails";
import { TextInsights } from "./TextInsights";

export function ArticleWorkspace({ article, onBack, onAnalyze, onAnalyzeText, textBusy, textReading, textReadFailed, busy, disabled }: {
  article: FreshArticle; onBack: () => void; onAnalyze: (key: string) => void; busy: boolean; disabled: boolean;
  onAnalyzeText: () => void; textBusy: boolean; textReading: boolean; textReadFailed: boolean;
}) {
  const { messages: m, locale } = useI18n();
  const [tab, setTab] = useState<"article" | "text" | "image">("article");
  const [imageFailed, setImageFailed] = useState(false);
  const id = useId();
  const local = useMemo(() => analyzeArticle(article), [article]);
  const labels = visualLabels(m), visual = article.visual;
  const ready = ["analyzed", "cached"].includes(visual?.status ?? "");
  const titleDate = formatDate(article.published_at, locale) || m.unknownDate;
  const tabs = [{ key: "article", label: m.wsArticleText, Icon: FileText }, { key: "text", label: m.wsTextAnalysis, Icon: BarChart3 }, { key: "image", label: m.wsImageAnalysis, Icon: ImageIcon }] as const;
  const body = article.extracted_text || article.content || article.excerpt || "";
  const region = visual?.preprocessing?.source_region;
  const themeIcons: Record<string, typeof Heart> = { health_medicine: Heart, education_research: GraduationCap, professional_work: BriefcaseBusiness, agriculture: Sprout, sports: Trophy, disaster: Flame, destruction: Flame, protest: Users, celebration: Sparkles, calm: Leaf };
  const imageElement = (className: string) => article.main_image_url && !imageFailed ? <img className={className} src={article.main_image_url} alt={m.wsSourceImage} referrerPolicy="no-referrer" onError={() => setImageFailed(true)} /> : <div className="ws-image-missing"><ImageIcon size={42} /><p>{article.main_image_url ? m.cvUnavailable : m.cvMissing}</p></div>;
  const tone = ready ? visual?.suitable !== true ? m.wsUnknown : labels.tones[visual.sentiment || ""] || m.wsUnknown : m.wsNotAnalyzed;
  const scene = ready ? labels.scenes[visual?.scene || ""] || m.wsUnknown : m.wsNotAnalyzed;
  const faces = ready && visual?.face_status === "success" && visual.face_count != null ? formatNumber(visual.face_count, locale) : "—";

  return <section className="article-workspace" aria-label={m.viewAnalysis} data-testid="article-workspace">
    <div className="ws-toolbar"><button type="button" onClick={onBack} className="ws-back"><ArrowLeft size={18} className={locale === "ar" ? "rotate-180" : ""} />{m.wsBack}</button>
      <a href={article.source_url || article.canonical_url} target="_blank" rel="noreferrer noopener" className="ws-original-link">{m.wsOriginalLink}</a>
    </div>
    <div className={`ws-grid${tab === "text" ? " ws-grid-text" : ""}`}>
      <article className="ws-article ws-surface">
        <div className="ws-publisher"><span className="ws-avatar" style={{ background: publisherColor(article.source_name) }}>{publisherInitial(article.source_name)}</span><div><bdi dir="auto" className="ws-publisher-name">{article.source_name}</bdi><time dateTime={article.published_at || undefined}><bdi>{article.date_is_estimated ? `${m.estimatedDate} ` : ""}{titleDate}</bdi></time></div></div>
        <h1 dir="auto">{article.title}</h1>
        {article.excerpt ? <p className="ws-excerpt" dir="auto">{article.excerpt}</p> : null}
        <figure className="ws-photo">{imageElement("ws-hero-image")}</figure>
        {local.keyTerms.length ? <div className="ws-topic-tags" aria-label={m.keyTerms}><Tags size={21} />{local.keyTerms.map(term => <span key={term.term}><bdi dir="auto">{term.term}</bdi></span>)}</div> : null}
        <div className="ws-tabs" role="tablist" aria-label={m.viewAnalysis}>{tabs.map(({ key, label, Icon }, index) => <button key={key} id={`${id}-${key}`} type="button" role="tab" aria-selected={tab === key} aria-controls={`${id}-panel`} tabIndex={tab === key ? 0 : -1}
          onClick={() => setTab(key)} onKeyDown={event => { if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return; event.preventDefault(); const direction = (event.key === "ArrowRight" ? 1 : -1) * (locale === "ar" ? -1 : 1); const next = tabs[(index + direction + tabs.length) % tabs.length].key; setTab(next); document.getElementById(`${id}-${next}`)?.focus(); }}><Icon size={21} />{label}</button>)}</div>
        <div className="ws-tab-content" id={`${id}-panel`} role="tabpanel" aria-labelledby={`${id}-${tab}`}>
          {tab === "article" || tab === "text" ? <>
            {tab === "text" ? <section className="ws-source-facts"><h3>{m.textFacts}</h3><dl>{[
              [m.sourceLabel, article.source_name],
              [m.publishedLabel, `${article.date_is_estimated ? `${m.estimatedDate} ` : ""}${titleDate}`],
              [m.textAuthor, article.author || m.textUnknown],
              [m.languageLabel, article.language === "ar" ? m.languageAr : article.language === "en" ? m.languageEn : article.language],
              [m.textOrigin, article.origin === "live" ? m.originLive : article.origin === "archive" || article.id != null ? m.originArchive : m.textUnknown],
              [m.readingTime, `${formatNumber(local.readingMinutes, locale)} ${m.minutes}`],
            ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd><bdi dir="auto">{value}</bdi></dd></div>)}</dl><a href={article.source_url || article.canonical_url} target="_blank" rel="noreferrer noopener">{m.openOriginal}</a></section> : null}
            <p className="ws-text-scope">{m.wsAvailableText}</p><div dir="auto" className="ws-article-text">{body || m.noExcerpt}</div></> : <>
            <p className="ws-text-scope">{m.wsCropOverlay}</p><div className="ws-crop-preview">{imageElement("ws-crop-image")}
              {region?.length === 4 && !imageFailed && article.main_image_url ? <span className="ws-crop-outline" style={{ left: `${region[0] * 100}%`, top: `${region[1] * 100}%`, width: `${(region[2] - region[0]) * 100}%`, height: `${(region[3] - region[1]) * 100}%` }} /> : null}
            </div>{!region ? <p className="ws-text-scope">{m.wsNotRecorded}</p> : null}
          </>}
        </div>
      </article>
      <aside className="ws-insights ws-surface" data-testid="workspace-insights">
        {tab === "text" ? <TextInsights article={article} onAnalyze={onAnalyzeText} busy={textBusy} reading={textReading} readFailed={textReadFailed} disabled={disabled} /> : <>
        <header className="ws-insight-header"><div><h2><Sparkles size={26} />{m.wsImageSummary}</h2><p>{m.wsImageQuestion}</p></div><span className="ws-image-badge"><ImageIcon size={32} /></span></header>
        <div className="ws-insight-callout" data-testid="workspace-narrative">{imageNarrative(article, m)}</div>
        <div className="ws-metrics">{[{ Icon: Smile, label: m.wsTone, value: tone }, { Icon: Layers, label: m.wsScene, value: scene }, { Icon: Users, label: m.wsFaces, value: faces }].map(({ Icon, label, value }) => <div className="ws-metric" key={label}><Icon size={31} /><span>{label}</span><strong><bdi>{value}</bdi></strong></div>)}</div>
        <h3 className="ws-themes-title">{m.wsThemes}</h3>
        <div className="ws-theme-badges">{ready && visual?.themes.length ? visual.themes.map(theme => { const Icon = themeIcons[theme] || Layers; return <span className={theme === "health_medicine" || theme === "education_research" ? "ws-theme ws-theme-purple" : "ws-theme ws-theme-blue"} key={theme}><Icon size={20} />{labels.themes[theme] || m.wsUnknown}</span>; }) : <p className="ws-muted">{ready ? m.cvNoTheme : m.wsNotAnalyzed}</p>}</div>
        {visual?.validation?.flags?.length ? <div className="ws-image-notes">{visual.validation.flags.map(flag => <p key={flag}><Info size={18} /><span>{flag === "low_resolution" ? m.cvLowResolution : flag === "low_detail" ? m.cvLowDetail : flag === "first_frame_only" ? m.cvFirstFrame : m.wsUnknown}</span></p>)}</div> : null}
        <div className="ws-analysis-action"><p role="status">{busy ? m.cvAnalyzing : m[visualStatusKey(article)]}</p>{visual?.image_key ? <button type="button" className="btn-primary" disabled={disabled} onClick={() => onAnalyze(visual.image_key!)}>{busy ? m.cvAnalyzing : visual.status === "stale" ? m.wsRefreshAnalysis : m.cvAnalyze}</button> : null}</div>
        <VisualTechnicalDetails article={article} />
        <p className="ws-interpretation-note">{m.wsInterpretationNote}</p>
        </>}
      </aside>
    </div>
  </section>;
}
