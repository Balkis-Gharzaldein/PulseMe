"use client";

import { useEffect, useState } from "react";
import { AlertCircle, ArrowRight, Loader2, Search, Sparkles } from "lucide-react";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatMessage } from "@/lib/i18n/dictionary";

interface CollectionSectionProps {
  phase: "idle" | "loading" | "ready" | "error";
  sourceCount: number;
  canSearch: boolean;
  errorMessage: string | null;
  onSearch: () => void;
}

export function CollectionSection({
  phase,
  sourceCount,
  canSearch,
  errorMessage,
  onSearch,
}: CollectionSectionProps) {
  const { messages } = useI18n();
  const [step, setStep] = useState(0);
  const loading = phase === "loading";

  useEffect(() => {
    if (!loading) {
      setStep(0);
      return;
    }
    const timer = window.setInterval(() => {
      setStep((value) => (value + 1) % messages.collectingSteps.length);
    }, 2200);
    return () => window.clearInterval(timer);
  }, [loading, messages.collectingSteps.length]);

  return (
    <section className="px-4 pb-14 pt-2 sm:px-6 sm:pb-20">
      <div id="action" className="mx-auto max-w-5xl scroll-mt-32">
        <div
          className="relative overflow-hidden rounded-[32px] p-6 text-white sm:p-9"
          style={{
            background:
              "radial-gradient(900px 400px at 100% 0%, rgba(15,163,163,0.34), transparent 60%), linear-gradient(135deg, #0b1f3a 0%, #102a43 60%, #0a1a30 100%)",
            boxShadow: "0 30px 70px -40px rgba(11, 31, 58, 0.9)",
          }}
        >
          <div
            className="pointer-events-none absolute -end-16 -top-20 h-56 w-56 rounded-full"
            style={{ border: "1px solid rgba(110,231,220,0.25)" }}
          />
          <div
            className="pointer-events-none absolute -end-8 -top-10 h-36 w-36 rounded-full"
            style={{ border: "1px solid rgba(110,231,220,0.18)" }}
          />
          <svg
            className="pointer-events-none absolute inset-x-0 bottom-0 h-24 w-full opacity-30"
            viewBox="0 0 600 100"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <path
              d="M0 70h120l26-38 32 62 38-48 26 24h100l30-40 34 54 30-28h164"
              fill="none"
              stroke="#5ed3c7"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>

          <div className="relative flex flex-col gap-6 sm:flex-row sm:items-center sm:justify-between">
            <div className="max-w-xl">
              <span className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-[0.68rem] font-bold uppercase tracking-[0.16em] text-teal-100">
                <Sparkles size={12} />
                {formatMessage(messages.sourcesSelected, { n: sourceCount })}
              </span>
              <h2 className="mt-4 text-2xl font-extrabold tracking-[-0.02em] sm:text-[1.85rem]">
                {loading ? messages.collectingTitle : messages.actionTitle}
              </h2>
              <p className="mt-2 text-[0.88rem] leading-6 text-slate-300">
                {loading ? messages.collectingHint : messages.actionSubtitle}
              </p>
            </div>

            <div className="flex shrink-0 flex-col items-stretch gap-3 sm:items-end">
              <button
                type="button"
                onClick={onSearch}
                disabled={!canSearch || loading}
                className="btn-primary h-12 px-6 text-[0.92rem]"
              >
                {loading ? (
                  <Loader2 size={18} className="animate-spin" />
                ) : (
                  <Search size={18} />
                )}
                {loading ? messages.searchingButton : messages.searchButton}
                {!loading ? <ArrowRight size={16} className="rtl:rotate-180" /> : null}
              </button>
              <span className="text-center text-[0.68rem] font-medium text-slate-400 sm:text-end">
                {messages.footerMade}
              </span>
            </div>
          </div>

          {loading ? (
            <div className="relative mt-6 rounded-2xl bg-white/5 p-4">
              <div className="loading-sweep" />
              <div className="mt-3 flex items-center gap-2 text-[0.8rem] font-semibold text-teal-100">
                <span className="loading-dot" />
                <span key={step} className="animate-fade-in">
                  {messages.collectingSteps[step]}
                </span>
              </div>
            </div>
          ) : null}
        </div>

        {errorMessage ? (
          <div
            role="alert"
            className="animate-fade-up mt-4 flex items-start gap-3 rounded-2xl border px-4 py-3.5"
            style={{ background: "#fff8f1", borderColor: "#f4dcc3", color: "#8a4b12" }}
          >
            <AlertCircle size={18} className="mt-0.5 shrink-0" />
            <div className="text-[0.86rem] font-semibold leading-6">
              <p>{errorMessage}</p>
              <button
                type="button"
                onClick={onSearch}
                disabled={!canSearch}
                className="mt-1 text-[0.8rem] font-bold underline decoration-2 underline-offset-4 disabled:opacity-50"
              >
                {messages.retry}
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}
