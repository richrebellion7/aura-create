"use client";

import React from "react";

type Tone = "neutral" | "violet" | "success" | "warning" | "error";

const toneStyles: Record<Tone, string> = {
  neutral: "bg-white/[0.06] text-[var(--text-secondary)] border-white/[0.08]",
  violet: "bg-[var(--accent-violet-soft)] text-[#bca8ff] border-[var(--accent-violet-ring)]",
  success: "bg-emerald-500/12 text-emerald-300 border-emerald-500/25",
  warning: "bg-amber-500/12 text-amber-300 border-amber-500/25",
  error: "bg-rose-500/12 text-rose-300 border-rose-500/25",
};

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: {
  children: React.ReactNode;
  tone?: Tone;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap shrink-0 px-2.5 py-0.5 rounded-full text-[11px] font-medium border tracking-tight ${toneStyles[tone]} ${className}`}
    >
      {children}
    </span>
  );
}
