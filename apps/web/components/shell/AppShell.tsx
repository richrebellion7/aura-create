"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Clapperboard,
  Film,
  FolderKanban,
  Home,
  Settings,
  Share2,
  Sparkles,
  Wand2,
} from "lucide-react";
import { api, JobRecord } from "@/lib/api";
import { ProgressBar } from "@/components/ui/States";

const NAV_ITEMS = [
  { href: "/", label: "My Studio", icon: Home },
  { href: "/vault", label: "Media Vault", icon: Film },
  { href: "/references", label: "Reference Lab", icon: Wand2 },
  { href: "/workspace", label: "Project Workspace", icon: FolderKanban },
  { href: "/exports", label: "Publishing Hub", icon: Share2 },
  { href: "/settings", label: "Settings", icon: Settings },
];

function SidebarNav() {
  const pathname = usePathname();
  return (
    <nav className="px-3 space-y-1">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        const active =
          item.href === "/"
            ? pathname === "/"
            : pathname === item.href || pathname.startsWith(`${item.href}/`);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-[13px] font-medium transition-all duration-150 ${
              active
                ? "bg-[var(--accent-violet-soft)] text-white border border-[var(--accent-violet-ring)] shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]"
                : "text-[var(--text-secondary)] hover:text-white hover:bg-white/[0.04] border border-transparent"
            }`}
          >
            <Icon className={`h-4 w-4 ${active ? "text-[#bca8ff]" : "text-[var(--text-muted)]"}`} />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [health, setHealth] = useState<{ ok: boolean; gemini: boolean } | null>(null);
  const [activeJobs, setActiveJobs] = useState<JobRecord[]>([]);

  useEffect(() => {
    let mounted = true;
    const poll = async () => {
      try {
        const [h, j] = await Promise.all([api.health(), api.listJobs()]);
        if (!mounted) return;
        setHealth({ ok: h.status === "ok", gemini: h.gemini_configured });
        setActiveJobs(j.jobs.filter((job) => job.status === "queued" || job.status === "running"));
      } catch {
        if (mounted) setHealth({ ok: false, gemini: false });
      }
    };
    poll();
    const timer = setInterval(poll, 2500);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, []);

  return (
    <div className="min-h-screen flex bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Sidebar */}
      <aside className="w-64 shrink-0 border-r border-[var(--border-subtle)] bg-[var(--bg-surface)]/80 backdrop-blur-xl flex flex-col justify-between sticky top-0 h-screen">
        <div>
          <div className="px-5 pt-6 pb-5 flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-[#7c5cff] to-[#4f35c7] flex items-center justify-center shadow-[0_0_24px_-4px_rgba(124,92,255,0.7)]">
              <Clapperboard className="h-4.5 w-4.5 text-white" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight text-white flex items-center gap-1.5">
                AuraCreate
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--accent-violet-soft)] text-[#bca8ff]">
                  STUDIO
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">AI Reel Director</p>
            </div>
          </div>

          <Suspense fallback={<div className="px-3 space-y-1 h-52" />}>
            <SidebarNav />
          </Suspense>
        </div>

        {/* Bottom status & active jobs */}
        <div className="p-4 space-y-3 border-t border-[var(--border-subtle)]">
          {activeJobs.slice(0, 2).map((job) => (
            <ProgressBar
              key={job.id}
              progress={job.progress}
              stage={job.stage}
              onCancel={() => api.cancelJob(job.id).catch(() => undefined)}
            />
          ))}

          <div className="rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-subtle)] px-3.5 py-2.5 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span
                className={`h-2 w-2 rounded-full ${
                  health?.ok ? "bg-emerald-400 shadow-[0_0_8px_#34d399]" : "bg-rose-400"
                }`}
              />
              <span className="text-[11px] text-[var(--text-secondary)]">
                {health?.ok ? "Engine Online" : "API Offline"}
              </span>
            </div>
            <div className="flex items-center gap-1 text-[11px] font-mono text-[var(--text-muted)]">
              <Sparkles className="h-3 w-3 text-[#bca8ff]" />
              <span>{health?.gemini ? "Gemini" : "No Key"}</span>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 overflow-y-auto">
        <div className="max-w-[1440px] mx-auto px-8 py-8">{children}</div>
      </main>
    </div>
  );
}
