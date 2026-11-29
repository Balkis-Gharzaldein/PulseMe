import { BellRing, GitCompareArrows, LockKeyhole } from "lucide-react";
import { SectionHeading } from "@/components/ui/SectionHeading";
import { useI18n } from "@/lib/i18n/LocaleProvider";

export function RoadmapSection() {
  const { messages } = useI18n();
  return (
    <section id="roadmap" className="px-4 py-14 sm:px-6 sm:py-20">
      <div className="mx-auto max-w-5xl">
        <SectionHeading index="05" title={messages.roadmapTitle} subtitle={messages.roadmapSubtitle} />
        <div className="mt-7 grid gap-3 md:grid-cols-2">
          <RoadmapCard icon={<BellRing size={21} />} title={messages.monitoringTitle} body={messages.monitoringBody} label={messages.comingSoon} />
          <RoadmapCard icon={<GitCompareArrows size={21} />} title={messages.compareTitle} body={messages.compareBody} label={messages.comingSoon} />
        </div>
      </div>
    </section>
  );
}

function RoadmapCard({ icon, title, body, label }: { icon: React.ReactNode; title: string; body: string; label: string }) {
  return <div className="card relative overflow-hidden p-6 opacity-75"><div className="flex items-start justify-between gap-4"><span className="squircle inline-flex h-12 w-12 items-center justify-center" style={{ background: "#edf1f7", color: "var(--navy)" }}>{icon}</span><span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-[0.67rem] font-bold text-slate-400"><LockKeyhole size={11} />{label}</span></div><h3 className="mt-5 text-lg font-extrabold text-[color:var(--navy)]">{title}</h3><p className="mt-2 max-w-md text-sm leading-6 text-[color:var(--muted)]">{body}</p></div>;
}
