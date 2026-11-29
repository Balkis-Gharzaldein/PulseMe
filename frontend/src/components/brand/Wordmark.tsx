import type { ReactNode } from "react";

interface WordmarkProps {
  mark?: ReactNode;
  size?: "sm" | "md" | "lg";
  subtitle?: string;
}

const SIZES = {
  sm: "text-[1.05rem]",
  md: "text-[1.35rem]",
  lg: "text-4xl sm:text-5xl",
};

export function Wordmark({ mark, size = "md", subtitle }: WordmarkProps) {
  return (
    <span className="inline-flex items-center gap-2.5" dir="ltr">
      {mark}
      <span className="flex flex-col leading-none">
        <span
          className={`font-extrabold tracking-[-0.035em] ${SIZES[size]}`}
          style={{ color: "var(--navy)" }}
        >
          Pulse<span style={{ color: "var(--teal)" }}>Me</span>
        </span>
        {subtitle ? (
          <span className="mt-1 text-[0.62rem] font-medium uppercase tracking-[0.22em] text-slate-400">
            {subtitle}
          </span>
        ) : null}
      </span>
    </span>
  );
}
