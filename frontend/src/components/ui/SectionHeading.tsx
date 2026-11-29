export function SectionHeading({
  index,
  title,
  subtitle,
  aside,
}: {
  index: string;
  title: string;
  subtitle: string;
  aside?: React.ReactNode;
}) {
  return (
    <div className="reveal flex flex-wrap items-end justify-between gap-4">
      <div>
        <div className="flex items-center gap-2">
          <span
            className="text-[0.68rem] font-black tracking-[0.2em]"
            style={{ color: "var(--teal)" }}
          >
            {index}
          </span>
          <span className="h-px w-8" style={{ background: "var(--teal)" }} />
        </div>
        <h2 className="mt-3 text-2xl font-extrabold tracking-[-0.02em] text-[color:var(--navy)] sm:text-[2rem]">
          {title}
        </h2>
        <p className="mt-2 max-w-2xl text-[0.92rem] leading-6 text-[color:var(--muted)]">
          {subtitle}
        </p>
      </div>
      {aside}
    </div>
  );
}
