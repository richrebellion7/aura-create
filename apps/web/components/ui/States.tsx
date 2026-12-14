"use client";

import React from "react";
import { AlertTriangle, X } from "lucide-react";

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-xl bg-white/[0.06] ${className}`} />;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center text-center rounded-2xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-surface)]/50 px-8 py-14">
      <div className="h-11 w-11 rounded-xl bg-[var(--accent-violet-soft)] border border-[var(--accent-violet-ring)] flex items-center justify-center text-[#bca8ff] mb-4">
        {icon}
      </div>
      <h3 className="text-sm font-semibold text-[var(--text-primary)]">{title}</h3>
      <p className="text-xs text-[var(--text-secondary)] max-w-md mt-1.5 leading-relaxed">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
      <div className="flex items-center gap-2.5">
        <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="px-2.5 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-rose-100 font-medium cursor-pointer"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function ProgressBar({
  progress,
  stage,
  onCancel,
}: {
  progress: number;
  stage: string;
  onCancel?: () => void;
}) {
  return (
    <div className="rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-strong)] p-3.5 space-y-2">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="text-[var(--text-primary)] font-medium truncate">{stage}</span>
        <div className="flex items-center gap-2 shrink-0">
          <span className="font-mono text-[11px] text-[#bca8ff] tabular-nums">{progress}%</span>
          {onCancel && (
            <button
              onClick={onCancel}
              title="Cancel job"
              className="p-1 rounded-md text-[var(--text-muted)] hover:text-rose-300 hover:bg-rose-500/10 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>
      <div className="h-1.5 w-full rounded-full bg-white/[0.06] overflow-hidden">
        <div
          className="h-full rounded-full bg-gradient-to-r from-[#7c5cff] to-[#a78bfa] transition-all duration-300"
          style={{ width: `${Math.max(4, Math.min(100, progress))}%` }}
        />
      </div>
    </div>
  );
}
