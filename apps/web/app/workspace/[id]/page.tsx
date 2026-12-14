"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  History,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  api,
  AssetRecord,
  JobRecord,
  ProjectMessage,
  ProjectRecord,
  RenderRecord,
  subscribeToJob,
  TimelineVersion,
} from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Select, Textarea } from "@/components/ui/Input";
import { ErrorBanner, ProgressBar, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

function ProjectDetailInner() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const { toast } = useToast();

  const [project, setProject] = useState<ProjectRecord | null>(null);
  const [versions, setVersions] = useState<TimelineVersion[]>([]);
  const [renders, setRenders] = useState<RenderRecord[]>([]);
  const [messages, setMessages] = useState<ProjectMessage[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [chatInput, setChatInput] = useState("");
  const [preset, setPreset] = useState<"final" | "preview">("final");
  const [audioAssets, setAudioAssets] = useState<AssetRecord[]>([]);
  const [musicAssetId, setMusicAssetId] = useState<string>("");
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);
  const [sending, setSending] = useState(false);

  const loadWorkspace = useCallback(async () => {
    setError(null);
    try {
      const [projData, jobsRes, assetsRes] = await Promise.all([
        api.getProject(projectId),
        api.listJobs(),
        api.listAssets(),
      ]);
      setProject(projData.project);
      setVersions(projData.versions);
      setRenders(projData.renders);
      setMessages(projData.messages);
      const audios = assetsRes.assets.filter((a) => a.kind === "audio");
      setAudioAssets(audios);
      if (projData.versions.length > 0 && !selectedVersionId) {
        setSelectedVersionId(projData.versions[0].id);
      }
      if (!musicAssetId) {
        const latestAudioId = projData.versions[0]?.timeline?.audio?.[0]?.asset_id;
        const fallback = audios.find((a) => a.filename !== "song.mp3") || audios[0];
        setMusicAssetId(projData.project.music_asset_id || latestAudioId || fallback?.asset_id || "");
      }
      const running = jobsRes.jobs.find(
        (j) => j.project_id === projectId && (j.status === "queued" || j.status === "running")
      );
      if (running) {
        setActiveJob(running);
        subscribeToJob(
          running.id,
          (j) => setActiveJob(j),
          () => {
            setActiveJob(null);
            loadWorkspace();
          }
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workspace");
    } finally {
      setLoading(false);
    }
  }, [projectId, selectedVersionId]);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  const handleSend = async (e?: React.FormEvent, overridePrompt?: string) => {
    e?.preventDefault();
    const content = (overridePrompt ?? chatInput).trim();
    if (!content) return;
    setSending(true);
    if (!overridePrompt) setChatInput("");
    try {
      const { job } = await api.sendMessage(projectId, {
        content,
        preset,
        music_asset_id: musicAssetId || null,
      });
      setActiveJob(job);
      setMessages((prev) => [
        ...prev,
        { id: `tmp-${Date.now()}`, role: "user", content, tool_activity: [], created_at: new Date().toISOString() },
      ]);
      subscribeToJob(
        job.id,
        (j) => setActiveJob(j),
        (done) => {
          setActiveJob(null);
          setSending(false);
          if (done.status === "succeeded") {
            toast({ title: "Reel updated & rendered", tone: "success" });
          } else if (done.status === "failed") {
            toast({ title: "Render failed", description: done.error || "Check QA details", tone: "error" });
          }
          loadWorkspace().then(() => {
            const vid = done.result?.version_id as string | undefined;
            if (vid) setSelectedVersionId(vid);
          });
        }
      );
    } catch (err) {
      setSending(false);
      toast({ title: "Director request failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  const handleRestore = async (versionId: string) => {
    try {
      const res = await api.restoreVersion(versionId);
      setActiveJob(res.job);
      toast({ title: `Restored as v${res.version.version}`, description: "Re-rendering restored timeline...", tone: "info" });
      subscribeToJob(
        res.job.id,
        (j) => setActiveJob(j),
        () => {
          setActiveJob(null);
          setSelectedVersionId(res.version.id);
          loadWorkspace();
        }
      );
    } catch (err) {
      toast({ title: "Restore failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  const activeVersion = versions.find((v) => v.id === selectedVersionId) || versions[0] || null;
  const activeRender = activeVersion
    ? renders.find((r) => r.version_id === activeVersion.id && r.status === "succeeded") ||
      renders.find((r) => r.version_id === activeVersion.id)
    : null;

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-12 w-72" />
        <div className="grid grid-cols-12 gap-5">
          <Skeleton className="col-span-4 h-[640px]" />
          <Skeleton className="col-span-4 h-[640px]" />
          <Skeleton className="col-span-4 h-[640px]" />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link href="/workspace">
            <Button variant="ghost" size="sm" icon={<ArrowLeft className="h-4 w-4" />}>
              Projects
            </Button>
          </Link>
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-white">
              {project?.title || "Workspace"}
            </h1>
            <p className="text-xs text-[var(--text-secondary)]">
              {versions.length} version(s) · 9:16 Vertical Studio
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {audioAssets.length > 0 && (
            <Select
              className="w-52 h-9 text-xs"
              value={musicAssetId}
              onChange={(e) => setMusicAssetId(e.target.value)}
              title="Music Track"
            >
              <option value="">Auto music track</option>
              {audioAssets.map((a) => (
                <option key={a.asset_id} value={a.asset_id}>
                  {a.filename} ({Math.round(a.audio?.bpm ?? 0)} BPM)
                </option>
              ))}
            </Select>
          )}
          <Select className="w-40 h-9 text-xs" value={preset} onChange={(e) => setPreset(e.target.value as "final" | "preview")}>
            <option value="final">Final 1080×1920</option>
            <option value="preview">Preview 540×960</option>
          </Select>
          {activeRender?.status === "succeeded" && (
            <Link href="/exports">
              <Button variant="secondary" size="sm">Open Publishing Hub</Button>
            </Link>
          )}
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={loadWorkspace} />}
      {activeJob && (
        <ProgressBar
          progress={activeJob.progress}
          stage={activeJob.stage}
          onCancel={() => api.cancelJob(activeJob.id)}
        />
      )}

      {/* Three-Pane Studio */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        {/* Pane 1: Director Chat */}
        <Card className="xl:col-span-4 flex flex-col h-[700px]">
          <CardHeader className="border-b border-[var(--border-subtle)] pb-3">
            <CardTitle className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-[#bca8ff]" />
              Creative Director
            </CardTitle>
          </CardHeader>

          <div className="flex-1 overflow-y-auto p-4 space-y-3.5">
            {messages.length === 0 ? (
              <div className="text-xs text-[var(--text-secondary)] rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-subtle)] p-4 leading-relaxed">
                Describe your reel below (e.g. <span className="text-white">&ldquo;cinematic 25s travel reel starting with the coastal drone shot&rdquo;</span>) to generate your first Timeline and MP4.
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                    m.role === "user"
                      ? "bg-[var(--accent-violet-soft)] border border-[var(--accent-violet-ring)] text-white ml-6"
                      : "bg-[var(--bg-elevated)] border border-[var(--border-subtle)] text-[var(--text-primary)] mr-4"
                  }`}
                >
                  <p>{m.content}</p>
                  {m.tool_activity.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-2">
                      {m.tool_activity.map((t, i) => (
                        <span
                          key={i}
                          className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-black/40 text-[#bca8ff]"
                        >
                          {t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>

          <div className="p-3.5 border-t border-[var(--border-subtle)] space-y-2.5">
            {versions.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {[
                  "Make it 20 seconds",
                  "Start with the drone shot",
                  "Warmer golden hour grade",
                ].map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    disabled={sending || Boolean(activeJob)}
                    onClick={() => handleSend(undefined, chip)}
                    className="text-[11px] px-2.5 py-1 rounded-full bg-white/[0.05] hover:bg-white/[0.1] text-[var(--text-secondary)] hover:text-white cursor-pointer disabled:opacity-40"
                  >
                    {chip}
                  </button>
                ))}
              </div>
            )}

            <form onSubmit={handleSend} className="flex gap-2 items-end">
              <Textarea
                rows={2}
                placeholder={versions.length === 0 ? "Describe the reel to generate..." : "Refine by chat (e.g. start with beach clip)..."}
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSend();
                  }
                }}
              />
              <Button
                type="submit"
                size="md"
                loading={sending || Boolean(activeJob)}
                icon={<Send className="h-4 w-4" />}
                aria-label="Send message"
              />
            </form>
          </div>
        </Card>

        {/* Pane 2: 9:16 Video Preview + Timeline Strip */}
        <Card className="xl:col-span-4 flex flex-col h-[700px]">
          <CardHeader className="border-b border-[var(--border-subtle)] pb-3 flex flex-row items-center justify-between">
            <CardTitle>
              9:16 Preview {activeVersion ? `· v${activeVersion.version}` : ""}
            </CardTitle>
            {activeRender && (
              <Badge tone={activeRender.status === "succeeded" ? "success" : activeRender.status === "failed" ? "error" : "violet"}>
                {activeRender.status}
              </Badge>
            )}
          </CardHeader>
          <CardContent className="flex-1 flex flex-col items-center justify-between py-4 overflow-y-auto gap-4">
            {activeRender?.status === "succeeded" ? (
              <div className="w-[260px] aspect-[9/16] rounded-[26px] border-4 border-white/10 bg-black overflow-hidden shadow-[0_20px_60px_-15px_rgba(0,0,0,0.8)]">
                <video
                  key={activeRender.id}
                  src={api.renderVideoUrl(activeRender.id)}
                  controls
                  playsInline
                  className="h-full w-full object-cover"
                />
              </div>
            ) : (
              <div className="w-[260px] aspect-[9/16] rounded-[26px] border border-dashed border-[var(--border-strong)] bg-black/50 flex flex-col items-center justify-center p-6 text-center">
                <Sparkles className="h-7 w-7 text-[#bca8ff] mb-2" />
                <p className="text-xs font-medium text-white">No rendered MP4 selected</p>
                <p className="text-[11px] text-[var(--text-muted)] mt-1">
                  Send a prompt in the Director pane to generate and render your reel.
                </p>
              </div>
            )}

            {/* Timeline Clip Strip */}
            {activeVersion && (
              <div className="w-full space-y-2">
                <p className="text-[11px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
                  Timeline Clips ({activeVersion.timeline.clips.length})
                </p>
                <div className="flex gap-1.5 overflow-x-auto pb-1">
                  {activeVersion.timeline.clips.map((c) => {
                    const dur = ((c.src_out - c.src_in) / (c.speed || 1)).toFixed(2);
                    return (
                      <div
                        key={c.id}
                        className="min-w-[92px] rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-subtle)] p-2 space-y-1 shrink-0"
                      >
                        <div className="flex items-center justify-between text-[10px] font-mono text-[#bca8ff]">
                          <span>{c.id}</span>
                          <span>{dur}s</span>
                        </div>
                        <p className="text-[10px] text-[var(--text-muted)] truncate">
                          {c.transition_in?.type || "cut"} · {c.motion !== "none" ? c.motion : c.crop}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Pane 3: Versions & Automated QA */}
        <Card className="xl:col-span-4 flex flex-col h-[700px]">
          <CardHeader className="border-b border-[var(--border-subtle)] pb-3">
            <CardTitle className="flex items-center gap-2">
              <History className="h-4 w-4 text-[#bca8ff]" />
              Versions & QA Report
            </CardTitle>
          </CardHeader>
          <CardContent className="flex-1 overflow-y-auto pt-4 space-y-5">
            {/* Versions */}
            <div className="space-y-2.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                Immutable Versions
              </p>
              {versions.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No versions yet.</p>
              ) : (
                versions.map((v) => {
                  const selected = activeVersion?.id === v.id;
                  return (
                    <div
                      key={v.id}
                      onClick={() => setSelectedVersionId(v.id)}
                      className={`rounded-xl border p-3 transition-all cursor-pointer ${
                        selected
                          ? "border-[var(--accent-violet)] bg-[var(--accent-violet-soft)]/50"
                          : "border-[var(--border-subtle)] bg-[var(--bg-elevated)] hover:border-[var(--border-strong)]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-mono font-semibold text-white">v{v.version}</span>
                          <Badge tone={v.created_by === "ai" ? "violet" : "neutral"}>{v.created_by}</Badge>
                        </div>
                        {v.version !== versions[0]?.version && (
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleRestore(v.id);
                            }}
                            className="inline-flex items-center gap-1 text-[11px] text-[#bca8ff] hover:underline cursor-pointer"
                          >
                            <RotateCcw className="h-3 w-3" /> Restore
                          </button>
                        )}
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] mt-1">{v.summary}</p>
                    </div>
                  );
                })
              )}
            </div>

            {/* Automated QA */}
            {activeRender?.qa_report && (
              <div className="space-y-2.5 pt-4 border-t border-[var(--border-subtle)]">
                <div className="flex items-center justify-between">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
                    <ShieldCheck className="h-3.5 w-3.5 text-[#bca8ff]" /> Automated QA
                  </p>
                  <Badge tone={activeRender.qa_report.passed ? "success" : "error"}>
                    {activeRender.qa_report.passed ? "ALL PASSED" : "FAILED"}
                  </Badge>
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px] font-mono">
                  <div className="rounded-lg bg-[var(--bg-elevated)] p-2.5 border border-[var(--border-subtle)]">
                    <span className="text-[var(--text-muted)] block">Specs</span>
                    <span className="text-white">
                      {activeRender.qa_report.width}×{activeRender.qa_report.height} · {activeRender.qa_report.duration_s.toFixed(1)}s
                    </span>
                  </div>
                  <div className="rounded-lg bg-[var(--bg-elevated)] p-2.5 border border-[var(--border-subtle)]">
                    <span className="text-[var(--text-muted)] block">Loudness / Beat</span>
                    <span className="text-white">
                      {activeRender.qa_report.integrated_lufs?.toFixed(1) ?? "—"} LUFS ·{" "}
                      {activeRender.qa_report.cut_on_beat_ratio !== null &&
                      activeRender.qa_report.cut_on_beat_ratio !== undefined
                        ? `${Math.round(activeRender.qa_report.cut_on_beat_ratio * 100)}%`
                        : "—"}
                    </span>
                  </div>
                </div>

                <div className="space-y-1.5">
                  {activeRender.qa_report.checks.map((chk) => (
                    <div
                      key={chk.name}
                      className="flex items-start gap-2 rounded-lg bg-[var(--bg-elevated)] px-3 py-2 border border-[var(--border-subtle)] text-xs"
                    >
                      {chk.passed ? (
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0 mt-0.5" />
                      ) : (
                        <XCircle className="h-3.5 w-3.5 text-rose-400 shrink-0 mt-0.5" />
                      )}
                      <div className="min-w-0">
                        <p className="font-mono text-[11px] text-white">{chk.name}</p>
                        <p className="text-[11px] text-[var(--text-secondary)]">{chk.message}</p>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function ProjectDetailWorkspace() {
  return (
    <Suspense fallback={<Skeleton className="h-[680px]" />}>
      <ProjectDetailInner />
    </Suspense>
  );
}
