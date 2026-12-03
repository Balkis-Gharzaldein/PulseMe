"use client";

import { ArrowDown, Search, Sparkles } from "lucide-react";
import { LogoMark } from "@/components/brand/LogoMark";
import { Wordmark } from "@/components/brand/Wordmark";
import { useI18n } from "@/lib/i18n/LocaleProvider";

export function Hero() {
  const { messages } = useI18n();

  const scrollToSearch = () => {
    document.getElementById("search")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <section
      id="overview"
      className="relative flex items-center justify-center overflow-hidden px-4 py-12 sm:px-6"
      style={{ minHeight: "calc(100svh - var(--nav-height))" }}
    >
      <div
        className="hero-orb animate-float"
        style={{
          width: 520,
          height: 520,
          top: "2%",
          insetInlineEnd: "-10%",
          background: "rgba(15, 163, 163, 0.22)",
        }}
      />
      <div
        className="hero-orb"
        style={{
          width: 420,
          height: 420,
          bottom: "-12%",
          insetInlineStart: "-8%",
          background: "rgba(11, 31, 58, 0.14)",
        }}
      />
      <div
        className="hero-orb"
        style={{
          width: 260,
          height: 260,
          top: "28%",
          insetInlineStart: "18%",
          background: "rgba(94, 211, 199, 0.18)",
        }}
      />

      <div className="relative mx-auto flex w-full max-w-3xl flex-col items-center text-center">
        <div className="relative mb-7 animate-fade-up">
          <span
            className="absolute inset-0 rounded-full"
            style={{ border: "1px solid rgba(15,163,163,0.35)", animation: "pulse-ring 3.6s ease-out infinite" }}
          />
          <LogoMark size={78} style={{ borderRadius: 26 }} />
        </div>

        <div className="animate-fade-up" style={{ animationDelay: "80ms" }}>
          <Wordmark size="lg" />
        </div>

        <p
          className="animate-fade-up mt-5 max-w-2xl text-xl font-bold leading-snug text-[color:var(--navy)] sm:text-2xl"
          style={{ animationDelay: "140ms" }}
        >
          {messages.tagline}
        </p>
        <p
          className="animate-fade-up mt-4 max-w-xl text-[0.98rem] leading-7 text-[color:var(--muted)] sm:text-base"
          style={{ animationDelay: "200ms" }}
        >
          {messages.heroDescription}
        </p>

        <div
          className="animate-fade-up mt-9 flex flex-col items-center gap-3 sm:flex-row"
          style={{ animationDelay: "260ms" }}
        >
          <button type="button" onClick={scrollToSearch} className="btn-primary h-13 px-7 text-base">
            <Search size={18} />
            {messages.ctaStart}
          </button>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[color:var(--line)] bg-white/70 px-3.5 py-2 text-[0.74rem] font-semibold text-[color:var(--muted)]">
            <Sparkles size={13} style={{ color: "var(--teal)" }} />
            {messages.heroSources}
          </span>
        </div>

        <button
          type="button"
          onClick={scrollToSearch}
          className="mt-14 inline-flex flex-col items-center gap-1.5 text-[0.7rem] font-semibold uppercase tracking-[0.18em] text-slate-400"
        >
          {messages.scrollHint}
          <ArrowDown size={16} className="scroll-tip" />
        </button>
      </div>
    </section>
  );
}
