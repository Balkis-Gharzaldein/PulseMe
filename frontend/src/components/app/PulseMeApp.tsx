"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { SearchResponse, MatchMode, FreshArticle, SourceInfo, SourceType } from "@/lib/api/types";
import { ApiError, api } from "@/lib/api/client";
import { extractKeywords } from "@/lib/keywords/extract";
import { suggestRelated } from "@/lib/keywords/related";
import { SOURCE_TYPE_ORDER } from "@/lib/sources";
import { formatMessage } from "@/lib/i18n/dictionary";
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

type Phase = "idle" | "loading" | "ready" | "error";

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
  const [notice, setNotice] = useState<string | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [lastQuery, setLastQuery] = useState("");
  const [lastKeywords, setLastKeywords] = useState<string[]>([]);
  const [tourOpen, setTourOpen] = useState(false);
  const [debugEnabled, setDebugEnabled] = useState(false);
  const initializedSources = useRef(false);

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
  }, []);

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
    const finalKeywords = (keywordsDirty ? keywords : extractKeywords(intent)).map((value) => value.trim()).filter(Boolean).slice(0, 10);
    if (!finalKeywords.length) { setErrorMessage(messages.needQuery); setPhase("error"); document.getElementById("search")?.scrollIntoView({ behavior: "smooth" }); return; }
    if (!selected.length) { setErrorMessage(messages.needSources); setPhase("error"); document.getElementById("sources")?.scrollIntoView({ behavior: "smooth" }); return; }

    setPhase("loading");
    setErrorMessage(null);
    setNotice(null);
    setArticles([]);
    setSummary(null);
    setLastQuery(finalKeywords.join(" · "));
    setLastKeywords(finalKeywords);
    try {
      const result = await api.search({
        keywords: finalKeywords,
        sources: selected.filter((source) => source !== "gdelt"),
        match_mode: matchMode,
      });
      setSummary(result);
      if (result.status !== "failed") {
        setArticles(result.articles);
        setNotice(result.archive_refreshing && result.articles.length === 0
          ? messages.archiveWarming
          : result.status === "partial" ? messages.partialSearch : null);
        setPhase("ready");
        window.setTimeout(() => document.getElementById("results")?.scrollIntoView({ behavior: "smooth", block: "start" }), 120);
      } else {
        setPhase("error");
        setErrorMessage(messages.errorNetwork);
      }
    } catch (error) {
      setPhase("error");
      if (error instanceof ApiError && error.status === 409) setErrorMessage(messages.errorAlreadyRunning);
      else if (error instanceof ApiError && error.status === 422) setErrorMessage(messages.errorValidation);
      else if (error instanceof ApiError && error.timedOut) setErrorMessage(messages.errorTimeout);
      else setErrorMessage(messages.errorNetwork);
    }
  };

  const related = suggestRelated(intent, keywords);

  return (
    <>
      <TopNav />
      <main>
        <Hero />
        <SearchSection intent={intent} onIntentChange={(value) => { setIntent(value); setKeywordsDirty(false); }} keywords={keywords} related={related} matchMode={matchMode} onMatchModeChange={setMatchMode} onAddKeyword={addKeyword} onRemoveKeyword={(value) => { setKeywordsDirty(true); setKeywords((current) => current.filter((item) => item !== value)); }} onSuggest={() => { setKeywordsDirty(false); setKeywords(extractKeywords(intent)); }} onSubmit={runSearch} />
        <SourcesSection sources={sources} selected={selected} loading={sourcesLoading} error={sourcesError} onToggle={toggleSource} onSelectAll={() => setSelected(sources.filter((source) => source.enabled && source.configured).map((source) => source.source_type))} onClear={() => setSelected([])} onRetry={loadSources} />
        <CollectionSection phase={phase} sourceCount={selected.length} canSearch={Boolean(intent.trim() || keywords.length) && selected.length > 0} errorMessage={errorMessage} onSearch={runSearch} />
        <ExplorerSection phase={phase} articles={articles} query={lastQuery} keywords={lastKeywords} notice={notice} />
        <InsightsSection articles={articles} />
        <RoadmapSection />
      </main>
      <Footer />
      <GuidedTour open={tourOpen} onClose={() => setTourOpen(false)} />
      {debugEnabled ? <DebugPanel summary={summary} articleCount={articles.length} articles={articles} keywords={lastKeywords} /> : null}
    </>
  );
}
