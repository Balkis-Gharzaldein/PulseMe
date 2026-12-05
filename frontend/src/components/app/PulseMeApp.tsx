"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { SearchResponse, MatchMode, FreshArticle, SourceInfo, SourceType } from "@/lib/api/types";
import { ApiError, api } from "@/lib/api/client";
import { extractKeywords } from "@/lib/keywords/extract";
import { suggestRelated } from "@/lib/keywords/related";
import { SOURCE_TYPE_ORDER } from "@/lib/sources";
import { formatMessage, type Messages } from "@/lib/i18n/dictionary";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { TopNav } from "@/components/layout/TopNav";
import { Footer } from "@/components/layout/Footer";
import { Hero } from "@/components/hero/Hero";
import { GuidedTour, shouldOfferTour } from "@/components/guide/GuidedTour";
import { SearchSection } from "@/components/search/SearchSection";
import { SourcesSection } from "@/components/sources/SourcesSection";
import { CollectionSection } from "@/components/collection/CollectionSection";
import { ExplorerSection } from "@/components/explorer/ExplorerSection";
import { InsightsSection } from "@/components/insights/InsightsSection";
import { RoadmapSection } from "@/components/roadmap/RoadmapSection";
import { DebugPanel } from "@/components/debug/DebugPanel";
import { ArticleWorkspace } from "@/components/explorer/ArticleWorkspace";

type Phase = "idle" | "loading" | "ready" | "error";
type MessageKey = { [K in keyof Messages]: Messages[K] extends string ? K : never }[keyof Messages];
type LocalizedNotice = { key: MessageKey; values?: Record<string, string | number> };

const textInput = (a: FreshArticle) => ({
  key: `${a.canonical_url}|${a.content_hash}`, title: a.title.slice(0, 1000),
  content: a.content?.slice(0, 4000), excerpt: a.excerpt?.slice(0, 4000),
  extracted_text: a.extracted_text?.slice(0, 4000), language: a.language,
});

export function PulseMeApp() {
  const { messages } = useI18n();
  const [sources, setSources] = useState<SourceInfo[]>([]);
  const [selected, setSelected] = useState<SourceType[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(true);
  const [sourcesError, setSourcesError] = useState(false);
  const [intent, setIntent] = useState("");
  const [keywords, setKeywords] = useState<string[]>([]);
  const [keywordsDirty, setKeywordsDirty] = useState(false);
  const [articles, setArticles] = useState<FreshArticle[]>([]);
  const [summary, setSummary] = useState<SearchResponse | null>(null);
  const [matchMode, setMatchMode] = useState<MatchMode>("topic");
  const [expandQuery, setExpandQuery] = useState(true);
  const [lastWeek, setLastWeek] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [errorKey, setErrorKey] = useState<MessageKey | null>(null);
  const [lastQuery, setLastQuery] = useState("");
  const [lastKeywords, setLastKeywords] = useState<string[]>([]);
  const [tourOpen, setTourOpen] = useState(false);
  const [debugEnabled, setDebugEnabled] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [visionBusyKey, setVisionBusyKey] = useState<string | null>(null);
  const [analysisNotice, setAnalysisNotice] = useState<LocalizedNotice | null>(null);
  const [modelStatus, setModelStatus] = useState("loading");
  const [modelReason, setModelReason] = useState<string | null>(null);
  const searchEpoch = useRef(0);
  const initializedSources = useRef(false);
  const [workspaceKey, setWorkspaceKey] = useState<string | null>(null);
  const resultsScroll = useRef(0);
  const analysisRevision = useRef(0);
  const heavyRequest = useRef(false);
  const [textReading, setTextReading] = useState(false);
  const [textReadFailed, setTextReadFailed] = useState(false);
  const workspaceArticle = articles.find(article => article.canonical_url === workspaceKey);

  const openWorkspace = (article: FreshArticle) => {
    resultsScroll.current = window.scrollY;
    setWorkspaceKey(article.canonical_url);
    setTourOpen(false);
    window.requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: "instant" }));
    const epoch = searchEpoch.current, revision = ++analysisRevision.current;
    setTextReading(true);
    setTextReadFailed(false);
    const read = article.id != null && article.origin !== "live"
      ? api.readArticleAnalysis(article.id) : api.readLiveAnalysis(textInput(article));
    void read.then(analysis => {
      if (epoch === searchEpoch.current && revision === analysisRevision.current)
        setArticles(current => current.map(a => a.canonical_url === article.canonical_url ? { ...a, analysis } : a));
    }).catch(() => {
      if (epoch === searchEpoch.current && revision === analysisRevision.current) setTextReadFailed(true);
    }).finally(() => { if (revision === analysisRevision.current) setTextReading(false); });
  };
  const backToResults = () => {
    setWorkspaceKey(null);
    window.requestAnimationFrame(() => window.scrollTo({ top: resultsScroll.current, behavior: "instant" }));
  };
  const navigate = (section: string) => {
    setWorkspaceKey(null);
    window.requestAnimationFrame(() => document.getElementById(section)?.scrollIntoView({ block: "start" }));
  };

  const loadSources = useCallback(async () => {
    setSourcesLoading(true);
    setSourcesError(false);
    try {
      const result = await api.listSources();
      setSources(result);
      if (!initializedSources.current) {
        setSelected(result.filter((source) => source.enabled && source.configured).map((source) => source.source_type));
        initializedSources.current = true;
      }
    } catch {
      setSourcesError(true);
    } finally {
      setSourcesLoading(false);
    }
  }, []);

  useEffect(() => { void loadSources(); }, [loadSources]);
  useEffect(() => {
    let active = true;
    const update = () => api.analysisStatus().then(r => {
      if (active) { setModelStatus(r.status); setModelReason(r.reason ?? null); }
    }).catch(() => { if (active) setModelStatus("unavailable"); });
    void update();
    const timer = window.setInterval(update, 15_000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (!keywordsDirty) setKeywords(extractKeywords(intent));
    }, 240);
    return () => window.clearTimeout(timer);
  }, [intent, keywordsDirty]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (shouldOfferTour()) setTourOpen(true);
    }, 1500);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    setDebugEnabled(new URLSearchParams(window.location.search).get("debug") === "1");
  }, []);

  useEffect(() => {
    if (workspaceKey) return;
    let used = false;
    const onScroll = () => {
      if (used || window.scrollY < 8 || window.scrollY > window.innerHeight * 1.25) return;
      used = true;
      window.removeEventListener("scroll", onScroll);
      const target = document.getElementById("search");
      if (target) target.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [workspaceKey]);

  const toggleSource = (source: SourceType) => {
    setSelected((current) => current.includes(source) ? current.filter((value) => value !== source) : SOURCE_TYPE_ORDER.filter((value) => [...current, source].includes(value)));
  };

  const addKeyword = (value: string) => {
    const clean = value.trim().slice(0, 200);
    if (!clean) return;
    setKeywordsDirty(true);
    setKeywords((current) => current.some((item) => item.toLocaleLowerCase() === clean.toLocaleLowerCase()) || current.length >= 10 ? current : [...current, clean]);
  };

  const runSearch = async () => {
    if (phase === "loading") return;
    setWorkspaceKey(null);
    const finalKeywords = (keywordsDirty ? keywords : extractKeywords(intent)).map((value) => value.trim()).filter(Boolean).slice(0, 10);
    if (!finalKeywords.length) { setErrorKey("needQuery"); setPhase("error"); document.getElementById("search")?.scrollIntoView({ behavior: "smooth" }); return; }
    if (!selected.length) { setErrorKey("needSources"); setPhase("error"); document.getElementById("sources")?.scrollIntoView({ behavior: "smooth" }); return; }

    setPhase("loading");
    searchEpoch.current += 1;
    setAnalysisNotice(null);
    setErrorKey(null);
    setArticles([]);
    setSummary(null);
    const originalTopic = intent.trim() || finalKeywords[0];
    setLastQuery(originalTopic);
    setLastKeywords([originalTopic]);
    try {
      const result = await api.search({
        topic: originalTopic,
        keywords: finalKeywords,
        sources: selected.filter((source) => source !== "gdelt"),
        match_mode: matchMode,
        expand_query: expandQuery && matchMode === "topic",
        last_week: lastWeek,
      });
      setSummary(result);
      const liveMemoryDenied = result.source_results.some(s => s.source_type === "web_search" && s.errors.includes("memory_pressure"));
      if (result.status !== "failed" || liveMemoryDenied) {
        setArticles(result.articles);
        setPhase("ready");
        window.setTimeout(() => document.getElementById("results")?.scrollIntoView({ behavior: "smooth", block: "start" }), 120);
      } else {
        setPhase("error");
        setErrorKey("errorNetwork");
      }
    } catch (error) {
      setPhase("error");
      if (error instanceof ApiError && error.status === 409) setErrorKey("errorAlreadyRunning");
      else if (error instanceof ApiError && error.status === 422) setErrorKey("errorValidation");
      else if (error instanceof ApiError && error.timedOut) setErrorKey("errorTimeout");
      else setErrorKey("errorNetwork");
    }
  };

  const related = suggestRelated(intent, keywords);
  const analyzeImage = async (key: string) => {
    if (heavyRequest.current) return;
    heavyRequest.current = true;
    const epoch = searchEpoch.current;
    setVisionBusyKey(key);
    try {
      const result = await api.analyzeImage(key);
      if (epoch === searchEpoch.current) setArticles(current => current.map(article =>
        article.visual?.image_key === key ? { ...article, visual: result } : article));
    } catch (error) {
      if (epoch === searchEpoch.current) setArticles(current => current.map(article =>
        article.visual?.image_key === key ? { ...article, visual: { ...article.visual,
          status: "failed", reason: error instanceof ApiError && error.timedOut ? "vision_timeout" : "image_network_error" } } : article));
    } finally { setVisionBusyKey(null); heavyRequest.current = false; }
  };
  const analyzeSelectedText = async () => {
    if (!workspaceArticle || heavyRequest.current || textReading) return;
    heavyRequest.current = true;
    const article = workspaceArticle, epoch = searchEpoch.current;
    ++analysisRevision.current;
    setAnalyzing(true);
    setTextReadFailed(false);
    try {
      const analysis = article.id != null && article.origin !== "live"
        ? await api.analyzeArticle(article.id)
        : (await api.analyze([textInput(article)])).results[0];
      if (epoch !== searchEpoch.current) return;
      ++analysisRevision.current;
      setTextReading(false);
      if (epoch === searchEpoch.current) setArticles(current => current.map(a =>
        a.canonical_url === article.canonical_url && a.content_hash === article.content_hash ? { ...a, analysis } : a));
    } catch (error) {
      if (epoch !== searchEpoch.current) return;
      ++analysisRevision.current;
      setTextReading(false);
      if (epoch === searchEpoch.current) setArticles(current => current.map(a =>
        a.canonical_url === article.canonical_url ? { ...a, analysis: {
          status: "failed", reason: error instanceof ApiError && error.timedOut ? "analysis_timeout" : "network_error", entities: [],
        } } : a));
    } finally { setAnalyzing(false); heavyRequest.current = false; }
  };
  const analyzeLive = async () => {
    if (heavyRequest.current) return;
    heavyRequest.current = true;
    ++analysisRevision.current;
    setTextReading(false);
    const epoch = searchEpoch.current;
    const live = articles.filter(a => a.origin === "live").sort((a, b) => (b.relevance_score ?? 0) - (a.relevance_score ?? 0)).slice(0, 10);
    setAnalyzing(true);
    setAnalysisNotice(null);
    try {
      const response = await api.analyze(live.map(a => ({
        key: `${a.canonical_url}|${a.content_hash}`, title: a.title.slice(0, 1000),
        content: a.content?.slice(0, 4000), excerpt: a.excerpt?.slice(0, 4000),
        extracted_text: a.extracted_text?.slice(0, 4000), language: a.language,
      })));
      if (epoch !== searchEpoch.current) return;
      ++analysisRevision.current;
      setTextReading(false);
      const byKey = new Map(response.results.map(r => [r.key, r]));
      setArticles(current => current.map(a => ({ ...a, analysis: byKey.get(`${a.canonical_url}|${a.content_hash}`) ?? a.analysis })));
      const analyzed = response.results.filter(r => r.status === "analyzed" || r.status === "partial").length;
      const cached = response.results.filter(r => r.status === "cached").length;
      setAnalysisNotice({ key: "nlpOutcome", values: { analyzed, cached, other: response.results.length - analyzed - cached } });
    } catch {
      if (epoch === searchEpoch.current) setAnalysisNotice({ key: "nlpUnavailable" });
    } finally { setAnalyzing(false); heavyRequest.current = false; }
  };

  // Derive text from structured state so an existing notice follows locale changes.
  const liveMemoryDenied = summary?.source_results.some(s => s.source_type === "web_search" && s.errors.includes("memory_pressure"));
  const memoryDenied = summary?.expansion.reason === "memory_pressure" || liveMemoryDenied;
  const noticeParts = summary ? [
    summary.last_week ? messages.lastWeekApplied : null,
    summary.archive_broadened ? messages.archiveBroadened : null,
    memoryDenied ? (summary.articles.length || !liveMemoryDenied ? messages.resourceMemory : messages.memorySearchEmpty) : null,
    summary.archive_refreshing && summary.articles.length === 0 ? messages.archiveWarming : null,
    summary.status === "partial" && !memoryDenied ? messages.partialSearch : null,
    summary.expansion.status === "unavailable" && !memoryDenied ? messages.modelFallback : null,
  ].filter(Boolean) : [];
  const notice = noticeParts.join(" ") || null;

  return (
    <>
      <TopNav workspace={Boolean(workspaceArticle)} onNavigate={navigate} />
      <main>
        {workspaceArticle ? <ArticleWorkspace key={workspaceArticle.canonical_url} article={workspaceArticle} onBack={backToResults} onAnalyze={analyzeImage} onAnalyzeText={analyzeSelectedText} textBusy={analyzing} textReading={textReading} textReadFailed={textReadFailed} busy={Boolean(visionBusyKey) && visionBusyKey === workspaceArticle.visual?.image_key} disabled={Boolean(visionBusyKey) || analyzing || phase === "loading"} /> : null}
        <div hidden={Boolean(workspaceArticle)}>
        <Hero />
        <SearchSection intent={intent} onIntentChange={(value) => { setIntent(value); setKeywordsDirty(false); }} keywords={keywords} related={related} matchMode={matchMode} onMatchModeChange={setMatchMode} expandQuery={expandQuery} onExpandQueryChange={setExpandQuery} lastWeek={lastWeek} onLastWeekChange={setLastWeek} onAddKeyword={addKeyword} onRemoveKeyword={(value) => { setKeywordsDirty(true); setKeywords((current) => current.filter((item) => item !== value)); }} onSuggest={() => { setKeywordsDirty(false); setKeywords(extractKeywords(intent)); }} onSubmit={runSearch} />
        <SourcesSection sources={sources} selected={selected} loading={sourcesLoading} error={sourcesError} onToggle={toggleSource} onSelectAll={() => setSelected(sources.filter((source) => source.enabled && source.configured).map((source) => source.source_type))} onClear={() => setSelected([])} onRetry={loadSources} />
        <CollectionSection phase={phase} sourceCount={selected.length} canSearch={Boolean(intent.trim() || keywords.length) && selected.length > 0} errorMessage={errorKey ? messages[errorKey] : null} onSearch={runSearch} />
        {articles.length > 0 ? <div className="mx-auto max-w-6xl px-5 py-4">
          <p className="text-xs text-slate-500" role="status">{modelReason === "memory_pressure" ? messages.resourceMemory : modelStatus === "idle" ? messages.nlpIdle : modelStatus === "ready" ? messages.nlpReady : modelStatus === "loading" ? messages.nlpLoading : messages.nlpUnavailable}</p>
          {articles.some(a => a.origin === "live") ? <button className="btn-primary mt-3" disabled={analyzing || Boolean(visionBusyKey) || phase === "loading"} onClick={analyzeLive}>{analyzing ? messages.nlpAnalyzing : messages.nlpAnalyze}</button> : null}
          {analysisNotice ? <p className="mt-2 text-sm" role="status">{formatMessage(messages[analysisNotice.key], analysisNotice.values ?? {})}</p> : null}
        </div> : null}
        <ExplorerSection phase={phase} articles={articles} query={lastQuery} keywords={lastKeywords} notice={notice} emptyTitle={summary?.source_results.some(s => s.source_type === "web_search" && s.errors.includes("memory_pressure")) ? messages.memorySearchTitle : undefined} relatedQueries={summary?.queries_used.filter((q) => q !== summary.original_topic) ?? []} visionBusyKey={visionBusyKey} visionDisabled={Boolean(visionBusyKey) || analyzing || phase === "loading"} onAnalyzeImage={analyzeImage} onOpenAnalysis={openWorkspace} />
        <InsightsSection articles={articles} />
        <RoadmapSection />
        </div>
      </main>
      <Footer />
      <GuidedTour open={tourOpen} onClose={() => setTourOpen(false)} />
      {debugEnabled ? <DebugPanel summary={summary} articleCount={articles.length} articles={articles} keywords={lastKeywords} /> : null}
    </>
  );
}
