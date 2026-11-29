import { ArrowUp } from "lucide-react";
import { LogoMark } from "@/components/brand/LogoMark";
import { Wordmark } from "@/components/brand/Wordmark";
import { useI18n } from "@/lib/i18n/LocaleProvider";

export function Footer() {
  const { messages } = useI18n();
  return <footer className="border-t border-[color:var(--line)] px-4 py-8 sm:px-6"><div className="mx-auto flex max-w-6xl flex-col gap-5 sm:flex-row sm:items-center sm:justify-between"><div className="flex items-center gap-3"><Wordmark mark={<LogoMark size={32} />} size="sm" /><span className="hidden h-5 w-px bg-[color:var(--line)] sm:block" /><span className="text-[0.75rem] text-slate-400">{messages.footerNote}</span></div><div className="flex items-center justify-between gap-4 sm:justify-end"><span className="text-[0.72rem] text-slate-400">{messages.footerMade}</span><a href="#overview" className="btn-ghost inline-flex h-9 w-9 px-0" aria-label={messages.navOverview}><ArrowUp size={15} /></a></div></div></footer>;
}
