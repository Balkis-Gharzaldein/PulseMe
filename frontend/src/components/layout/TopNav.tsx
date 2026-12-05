"use client";

import { useEffect, useRef, useState } from "react";
import { BarChart3, House, Languages, Layers, Menu, Newspaper, Search, Sparkles, X } from "lucide-react";
import { LogoMark } from "@/components/brand/LogoMark";
import { Wordmark } from "@/components/brand/Wordmark";
import { useActiveSection } from "@/lib/hooks/useActiveSection";
import { useI18n } from "@/lib/i18n/LocaleProvider";

const SECTION_IDS = ["overview", "search", "sources", "results", "insights", "roadmap"];

export function TopNav({ workspace = false, onNavigate }: { workspace?: boolean; onNavigate?: (section: string) => void }) {
  const { messages, dir, toggleLocale } = useI18n();
  const active = useActiveSection(SECTION_IDS);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const headerRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const header = headerRef.current;
    if (!header) return;
    const update = () => document.documentElement.style.setProperty("--nav-height", `${Math.ceil(header.getBoundingClientRect().height)}px`);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(header);
    return () => observer.disconnect();
  }, []);

  const links = [
    { id: "overview", label: messages.navOverview, Icon: House },
    { id: "search", label: messages.navSearch, Icon: Search },
    { id: "sources", label: messages.navSources, Icon: Layers },
    { id: "results", label: messages.navResults, Icon: Newspaper },
    { id: "insights", label: messages.navInsights, Icon: BarChart3 },
    { id: "roadmap", label: messages.navRoadmap, Icon: Sparkles },
  ];

  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    const onPointerDown = (event: MouseEvent | TouchEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("touchstart", onPointerDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("touchstart", onPointerDown);
    };
  }, [menuOpen]);

  return (
    <header ref={headerRef} className={`sticky top-0 z-50 px-3 py-3 sm:px-5 sm:py-5 ${workspace ? "workspace-topnav" : ""}`}>
      <div ref={menuRef} className={workspace ? "ws-nav-inner" : "mx-auto max-w-6xl"} dir={workspace ? "ltr" : undefined}>
        <div className="glass flex items-center gap-3 rounded-full py-2 pe-2 ps-3 sm:pe-2.5 sm:ps-4">
          <a href="#overview" onClick={() => onNavigate?.("overview")} className={`tap flex items-center gap-2.5 ${workspace ? "ws-brand" : ""}`} aria-label="PulseMe">
            <LogoMark size={workspace ? 42 : 36} />
            <span className="hidden sm:block">
              <Wordmark size="sm" />
            </span>
            <span className="sm:hidden">
              <Wordmark size="sm" />
            </span>
          </a>

          <nav className="mx-auto hidden items-center gap-0.5 md:flex" aria-label={messages.sectionsLabel} dir={dir}>
            {links.map((link) => (
              <a
                key={link.id}
                  href={`#${link.id}`}
                  onClick={() => onNavigate?.(link.id)}
                  className={`tap rounded-full px-3 py-1.5 text-[0.82rem] font-semibold transition-colors ${workspace ? "ws-nav-link" : ""}`}
                style={{
                  color: active === link.id ? "var(--navy)" : "var(--muted)",
                  background: active === link.id ? "rgba(15, 163, 163, 0.1)" : "transparent",
                }}
              >
                {workspace ? <link.Icon size={20} /> : null}{link.label}
              </a>
            ))}
          </nav>

          <div className="ms-auto flex items-center gap-1.5 md:ms-0">
            <a
              href="#search"
              onClick={() => onNavigate?.("search")}
              className="tap hidden h-9 w-9 items-center justify-center rounded-full text-[color:var(--navy)] hover:bg-white/80 sm:inline-flex"
              aria-label={messages.navSearch}
            >
              <Search size={17} />
            </a>
            <button
              type="button"
              onClick={toggleLocale}
              aria-label={messages.langSwitchAria}
              className="btn-ghost h-9 gap-1.5 px-3 text-[0.78rem] font-bold"
            >
              <Languages size={15} />
              <span>{messages.langSwitch}</span>
            </button>
            <button
              type="button"
              onClick={() => setMenuOpen((value) => !value)}
              aria-expanded={menuOpen}
              aria-label={messages.menuLabel}
              className="tap inline-flex h-9 w-9 items-center justify-center rounded-full border border-[color:var(--line)] bg-white/80 md:hidden"
            >
              {menuOpen ? <X size={17} /> : <Menu size={17} />}
            </button>
          </div>
        </div>

        {menuOpen ? (
          <div className="glass animate-fade-in mt-2 rounded-3xl p-2 md:hidden">
            <div className="grid grid-cols-2 gap-1.5">
              {links.map((link) => (
                <a
                  key={link.id}
                  href={`#${link.id}`}
                  onClick={() => { setMenuOpen(false); onNavigate?.(link.id); }}
                  className="rounded-2xl px-3 py-2.5 text-sm font-semibold"
                  style={{
                    background:
                      active === link.id ? "rgba(15, 163, 163, 0.1)" : "rgba(255,255,255,0.6)",
                    color: active === link.id ? "var(--navy)" : "var(--muted)",
                  }}
                >
                  {link.label}
                </a>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </header>
  );
}
