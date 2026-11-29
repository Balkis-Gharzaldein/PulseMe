import type { CSSProperties } from "react";

interface LogoMarkProps {
  size?: number;
  className?: string;
  style?: CSSProperties;
}

export function LogoMark({ size = 44, className = "", style }: LogoMarkProps) {
  return (
    <span
      className={`relative inline-flex items-center justify-center squircle text-white shadow-[0_12px_28px_-14px_rgba(11,31,58,0.75)] ${className}`}
      style={{
        width: size,
        height: size,
        background: "linear-gradient(145deg, #1b3a5f 0%, #0b1f3a 62%, #081729 100%)",
        ...style,
      }}
      aria-hidden="true"
    >
      <span
        className="absolute inset-0 squircle opacity-70"
        style={{
          background:
            "linear-gradient(150deg, rgba(255,255,255,0.22), rgba(255,255,255,0) 55%)",
        }}
      />
      <svg
        viewBox="0 0 48 48"
        width={Math.round(size * 0.62)}
        height={Math.round(size * 0.62)}
        fill="none"
        className="relative"
      >
        <path
          d="M7 25h7.2l4.1-9.4 6.3 18.2 4.9-12.1 2.7 3.3H41"
          stroke="#6ee7dc"
          strokeWidth="3.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}
