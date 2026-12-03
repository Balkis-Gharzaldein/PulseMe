"use client";

import { Globe2, Info, Newspaper, RefreshCw, Rss } from "lucide-react";
import type { ComponentType } from "react";
import type { SourceInfo, SourceType } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { SOURCE_META, SOURCE_TYPE_ORDER } from "@/lib/sources";
import { SectionHeading } from "@/components/ui/SectionHeading";

const ICONS: Record<SourceType, ComponentType<{ size?: number }>> = {
  gdelt: Globe2,
  rss: Rss,
  website: Newspaper,
  web_search: Globe2,
};

interface SourcesSectionProps {
  sources: SourceInfo[];
  selected: SourceType[];
  loading: boolean;
  error: boolean;
  onToggle: (source: SourceType) => void;
  onSelectAll: () => void;
  onClear: () => void;
  onRetry: () => void;
}

export function SourcesSection({
  sources,
  selected,
  loading,
  error,
  onToggle,
  onSelectAll,
  onClear,
  onRetry,
}: SourcesSectionProps) {
  const { messages } = useI18n();

  const labels: Record<SourceType, { name: string; description: string }> = {
    gdelt: { name: messages.sourceGdelt, description: messages.sourceGdeltDesc },
    rss: { name: messages.sourceRss, description: messages.sourceRssDesc },
    website: { name: messages.sourceWebsite, description: messages.sourceWebsiteDesc },
    web_search: { name: messages.sourceWebSearch, description: messages.sourceWebSearchDesc },
  };

  const ordered = sources.filter((source) => source.source_type !== "gdelt").sort(
    (a, b) =>
      SOURCE_TYPE_ORDER.indexOf(a.source_type) - SOURCE_TYPE_ORDER.indexOf(b.source_type),
  );

  return (
    <section id="sources" className="relative px-4 py-14 sm:px-6 sm:py-20">
      <div className="mx-auto max-w-5xl">
        <SectionHeading
          index="02"
          title={messages.sourcesTitle}
          subtitle={messages.sourcesSubtitle}
          aside={
            <div className="flex items-center gap-1.5">
              <button type="button" onClick={onRetry} disabled={loading} aria-label={messages.refreshSources} title={messages.refreshSources} className="btn-ghost h-8 w-8 px-0"><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></button>
              <button type="button" onClick={onSelectAll} className="btn-ghost h-8 px-3 text-[0.74rem]">
                {messages.selectAll}
              </button>
              <button type="button" onClick={onClear} className="btn-ghost h-8 px-3 text-[0.74rem]">
                {messages.clearAll}
              </button>
            </div>
          }
        />

        {error ? (
          <div className="card mt-7 flex flex-col items-center gap-3 px-6 py-10 text-center">
            <p className="text-[0.92rem] font-semibold text-[color:var(--muted)]">
              {messages.sourcesError}
            </p>
            <button type="button" onClick={onRetry} className="btn-ghost h-9 px-4 text-[0.8rem]">
              <RefreshCw size={14} />
              {messages.retry}
            </button>
          </div>
        ) : (
          <div className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {loading && sources.length === 0
              ? [0, 1, 2].map((item) => (
                  <div key={item} className="card h-[172px] p-5">
                    <div className="skeleton h-11 w-11 squircle" />
                    <div className="skeleton mt-4 h-4 w-24 rounded-full" />
                    <div className="skeleton mt-3 h-3 w-full rounded-full" />
                    <div className="skeleton mt-2 h-3 w-2/3 rounded-full" />
                  </div>
                ))
              : ordered.map((source) => {
                  const type = source.source_type;
                  const meta = SOURCE_META[type];
                  const label = labels[type];
                  const Icon = ICONS[type];
                  const available = source.enabled && source.configured;
                  const needsSetup = !source.configured;
                  const active = selected.includes(type);

                  return (
                    <button
                      key={source.name}
                      type="button"
                      role="switch"
                      aria-checked={active}
                      aria-disabled={!available}
                      disabled={!available}
                      onClick={() => onToggle(type)}
                      className="card tap group relative overflow-hidden p-5 text-start disabled:cursor-not-allowed"
                      style={{
                        borderColor: active ? "rgba(15, 163, 163, 0.5)" : "var(--line)",
                        boxShadow: active
                          ? "0 18px 40px -22px rgba(15, 163, 163, 0.55)"
                          : undefined,
                        background: active ? "linear-gradient(180deg,#ffffff, #f7fffe)" : "#ffffff",
                        opacity: available ? 1 : 0.62,
                      }}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <span
                          className="squircle inline-flex h-11 w-11 items-center justify-center"
                          style={{ background: meta.soft, color: meta.accent }}
                        >
                          <Icon size={21} />
                        </span>
                        <span
                          aria-hidden="true"
                          className="ios-toggle"
                          data-on={active ? "true" : "false"}
                        />
                      </div>

                      <h3 className="mt-4 flex items-center gap-2 text-[0.98rem] font-bold text-[color:var(--navy)]">
                        {label.name}
                      </h3>
                      <p className="mt-1.5 text-[0.8rem] leading-5 text-[color:var(--muted)]">
                        {label.description}
                      </p>

                      <div className="mt-3 flex items-center gap-1.5 text-[0.68rem] font-bold uppercase tracking-[0.12em]">
                        <span
                          className="inline-block h-1.5 w-1.5 rounded-full"
                          style={{ background: available ? "var(--teal)" : "#94a3b8" }}
                        />
                        <span style={{ color: available ? "var(--teal-dark)" : "#94a3b8" }}>
                          {available
                            ? source.status === "sleeping" ? messages.sourceSleeping : type === "web_search" && source.status !== "ready" ? messages.sourceConfigured : messages.sourceReady
                            : needsSetup
                              ? messages.sourceNeedsSetup
                              : messages.sourceDisabled}
                        </span>
                      </div>

                      {needsSetup ? (
                        <p className="mt-2 flex items-start gap-1.5 text-[0.7rem] leading-5 text-slate-400">
                          <Info size={12} className="mt-1 shrink-0" />
                          <span>
                            {type === "website"
                              ? messages.sourceWebsiteSetupNote
                              : type === "web_search" ? messages.sourceWebSearchSetupNote : messages.sourceNotConfigured}
                          </span>
                        </p>
                      ) : null}
                      {type === "web_search" && source.status === "offline" ? <p className="mt-2 text-[0.7rem] leading-5 text-slate-400">{messages.sourceLocalOffline}</p> : null}
                      {type === "web_search" && typeof source.details.provider === "string" ? <p className="mt-2 text-[0.68rem] text-slate-400">{source.details.provider}</p> : null}
                    </button>
                  );
                })}
          </div>
        )}
      </div>
    </section>
  );
}
