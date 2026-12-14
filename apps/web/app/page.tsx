"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  Clapperboard,
  Film,
  FolderPlus,
  Music2,
  Sparkles,
  Upload,
  Wand2,
} from "lucide-react";
import {
  api,
  AssetRecord,
  JobRecord,
  Profile,
  ProjectRecord,
  RenderRecord,
  StyleBlueprint,
  subscribeToJob,
  UsageSummary,
} from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { Input, Select, Textarea } from "@/components/ui/Input";
import { Badge } from "@/components/ui/Badge";
import { EmptyState, ErrorBanner, ProgressBar, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

export default function MyStudioPage() {
  const router = useRouter();
  const { toast } = useToast();

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState<Profile>({
    name: "Tazeem",
    niche: "Travel & Lifestyle",
    platforms: ["Instagram Reels"],
    language: "English",
    default_duration_s: 30,
  });
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [assets, setAssets] = useState<AssetRecord[]>([]);
  const [blueprints, setBlueprints] = useState<StyleBlueprint[]>([]);
  const [exportsList, setExportsList] = useState<RenderRecord[]>([]);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);

  // Quick Create form
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [blueprintId, setBlueprintId] = useState<string>("");
  const [musicId, setMusicId] = useState<string>("");
  const [creating, setCreating] = useState(false);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [me, projRes, assetRes, refRes, expRes, usageRes] = await Promise.all([
        api.getMe(),
        api.listProjects(),
        api.listAssets(),
        api.listReferences(),
        api.listExports(),
        api.getUsage(),
      ]);
      setProfile(me);
      setProjects(projRes.projects);
      setAssets(assetRes.assets);
      setBlueprints(refRes.blueprints);
      setExportsList(expRes.exports);
      setUsage(usageRes);
      if (refRes.blueprints.length > 0 && !blueprintId) {
        setBlueprintId(refRes.blueprints[0].id);
      }
      const firstAudio = assetRes.assets.find((a) => a.kind === "audio");
      if (firstAudio && !musicId) {
        setMusicId(firstAudio.asset_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Studio");
    } finally {
      setLoading(false);
    }
  }, [blueprintId, musicId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleImportSamples = async () => {
    try {
      const { job } = await api.importSamples();
      setActiveJob(job);
      toast({ title: "Importing sample travel kit", description: "Analysing clips, beats & reference reel...", tone: "info" });
      subscribeToJob(
        job.id,
        (updated) => setActiveJob(updated),
        (done) => {
          setActiveJob(null);
          if (done.status === "succeeded") {
            toast({ title: "Sample kit ready", description: "8 clips/photos, music & blueprint loaded.", tone: "success" });
            loadAll();
          } else {
            toast({ title: "Sample import failed", description: done.error || "Unknown error", tone: "error" });
          }
        }
      );
    } catch (err) {
      toast({ title: "Import failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  const handleQuickCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim()) {
      toast({ title: "Enter a reel prompt", description: "Describe the reel you want AuraCreate to direct.", tone: "error" });
      return;
    }
    setCreating(true);
    try {
      const proj = await api.createProject({
        title: title.trim() || prompt.trim().slice(0, 44),
        brief: prompt.trim(),
        blueprint_id: blueprintId || null,
        music_asset_id: musicId || null,
      });
      await api.sendMessage(proj.id, {
        content: prompt.trim(),
        preset: "final",
        blueprint_id: blueprintId || null,
        music_asset_id: musicId || null,
      });
      toast({ title: "Director started", description: "Generating Timeline & rendering 9:16 MP4.", tone: "success" });
      router.push(`/workspace/${proj.id}`);
    } catch (err) {
      toast({ title: "Could not start project", description: err instanceof Error ? err.message : "Error", tone: "error" });
      setCreating(false);
    }
  };

  const visualAssetsCount = assets.filter((a) => a.kind !== "audio").length;
  const audioAssets = assets.filter((a) => a.kind === "audio");

  return (
    <div className="space-y-8">
      {/* Greeting Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-mono uppercase tracking-[0.18em] text-[#bca8ff] mb-2">
            AuraCreate Studio
          </p>
          <h1 className="text-3xl font-semibold tracking-tight text-white">
            Hey {profile.name}, what do you wanna cook today?
          </h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1.5">
            Upload raw clips, pick a reference vibe, and direct beat-synced 9:16 reels with real FFmpeg & Gemini.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          {visualAssetsCount === 0 && (
            <Button
              variant="secondary"
              onClick={handleImportSamples}
              icon={<Sparkles className="h-4 w-4 text-[#bca8ff]" />}
            >
              Load Sample Travel Kit
            </Button>
          )}
          <Link href="/vault">
            <Button variant="secondary" icon={<Upload className="h-4 w-4" />}>
              Upload Media
            </Button>
          </Link>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={loadAll} />}
      {activeJob && (
        <ProgressBar
          progress={activeJob.progress}
          stage={activeJob.stage}
          onCancel={() => api.cancelJob(activeJob.id)}
        />
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: "Vault Media", value: loading ? "—" : `${visualAssetsCount} clips/photos`, icon: Film },
          { label: "Style Blueprints", value: loading ? "—" : `${blueprints.length} extracted`, icon: Wand2 },
          { label: "Completed Reels", value: loading ? "—" : `${exportsList.length} QA-passed`, icon: CheckCircle2 },
          {
            label: "Total AI Spend",
            value: loading ? "—" : `$${(usage?.total_cost_usd ?? 0).toFixed(4)}`,
            icon: Sparkles,
          },
        ].map((stat) => {
          const Icon = stat.icon;
          return (
            <Card key={stat.label}>
              <CardContent className="pt-5 pb-5 flex items-center justify-between">
                <div>
                  <p className="text-xs text-[var(--text-secondary)]">{stat.label}</p>
                  <p className="text-xl font-semibold tracking-tight text-white mt-1 tabular-nums">
                    {stat.value}
                  </p>
                </div>
                <div className="h-10 w-10 rounded-xl bg-[var(--accent-violet-soft)] border border-[var(--accent-violet-ring)] flex items-center justify-center text-[#bca8ff]">
                  <Icon className="h-4.5 w-4.5" />
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Quick Create Hero */}
      <Card className="relative overflow-hidden border-[var(--border-strong)] bg-gradient-to-br from-[#141420] via-[#101016] to-[#120f1e]">
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <CardTitle className="text-base flex items-center gap-2">
                <Clapperboard className="h-4.5 w-4.5 text-[#bca8ff]" />
                Quick Create Reel
              </CardTitle>
              <CardDescription>
                Describe your story, pacing, and mood. The Creative Director plans a validated Timeline and renders a 1080×1920 MP4.
              </CardDescription>
            </div>
            <Badge tone="violet">9:16 · 30fps · Beat-Synced</Badge>
          </div>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleQuickCreate} className="space-y-4">
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="md:col-span-1 space-y-1.5">
                <label className="text-xs font-medium text-[var(--text-secondary)]">Project Title</label>
                <Input
                  placeholder="e.g. Vizag Golden Hour"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[var(--text-secondary)]">Style Blueprint</label>
                <Select value={blueprintId} onChange={(e) => setBlueprintId(e.target.value)}>
                  <option value="">Prompt-driven pacing</option>
                  {blueprints.map((bp) => (
                    <option key={bp.id} value={bp.id}>
                      {bp.name} ({bp.pacing.avg_shot_s.toFixed(1)}s cuts · {Math.round(bp.audio.bpm)} BPM)
                    </option>
                  ))}
                </Select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[var(--text-secondary)]">Music Track</label>
                <Select value={musicId} onChange={(e) => setMusicId(e.target.value)}>
                  <option value="">No music track</option>
                  {audioAssets.map((a) => (
                    <option key={a.asset_id} value={a.asset_id}>
                      {a.filename} ({Math.round(a.audio?.bpm ?? 0)} BPM)
                    </option>
                  ))}
                </Select>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-[var(--text-secondary)]">Creative Brief</label>
              <Textarea
                rows={3}
                placeholder="cinematic 30s travel reel starting with coastal drone footage, warm golden hour transitions, ending on the lighthouse"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex flex-wrap gap-2">
                {[
                  "cinematic 30s travel reel",
                  "fast 18s beach montage on beat",
                  "warm golden hour cafe & sunset story 24s",
                ].map((presetPrompt) => (
                  <button
                    key={presetPrompt}
                    type="button"
                    onClick={() => setPrompt(presetPrompt)}
                    className="text-[11px] px-2.5 py-1 rounded-full bg-white/[0.05] hover:bg-white/[0.1] text-[var(--text-secondary)] hover:text-white transition-colors cursor-pointer"
                  >
                    + {presetPrompt}
                  </button>
                ))}
              </div>
              <Button
                type="submit"
                size="lg"
                loading={creating}
                disabled={visualAssetsCount === 0}
                icon={<Sparkles className="h-4 w-4" />}
              >
                Direct & Render Reel
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Recent Projects & Completed Reels */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">Recent Projects</h2>
            <Link href="/workspace" className="text-xs text-[#bca8ff] hover:underline flex items-center gap-1">
              Open Workspace <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {loading ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Skeleton className="h-36" />
              <Skeleton className="h-36" />
            </div>
          ) : projects.length === 0 ? (
            <EmptyState
              icon={<FolderPlus className="h-5 w-5" />}
              title="No projects yet"
              description="Load the sample travel kit or upload your own footage in Media Vault, then direct your first 9:16 reel above."
              action={
                visualAssetsCount === 0 ? (
                  <Button onClick={handleImportSamples} icon={<Sparkles className="h-4 w-4" />}>
                    Load Sample Travel Kit
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {projects.map((p) => (
                <Card key={p.id} hover onClick={() => router.push(`/workspace/${p.id}`)}>
                  <CardHeader>
                    <div className="flex items-start justify-between gap-2">
                      <CardTitle className="truncate">{p.title}</CardTitle>
                      <Badge tone={p.renders_count ? "success" : "neutral"}>
                        {p.renders_count ? `${p.renders_count} rendered` : "Draft"}
                      </Badge>
                    </div>
                    <CardDescription className="line-clamp-2 min-h-[32px]">
                      {p.brief || "No brief yet"}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="flex items-center justify-between text-[11px] text-[var(--text-muted)] font-mono">
                    <span>{p.versions_count ?? 0} versions</span>
                    <span className="text-[#bca8ff] flex items-center gap-1">
                      Open <ArrowRight className="h-3 w-3" />
                    </span>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>

        {/* Completed Reels Column */}
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">Completed Reels</h2>
            <Link href="/exports" className="text-xs text-[#bca8ff] hover:underline">
              Publishing Hub
            </Link>
          </div>

          {loading ? (
            <Skeleton className="h-64" />
          ) : exportsList.length === 0 ? (
            <EmptyState
              icon={<Music2 className="h-5 w-5" />}
              title="No exported reels yet"
              description="QA-passed 1080×1920 renders appear here ready for preview and download."
            />
          ) : (
            <div className="space-y-3">
              {exportsList.slice(0, 4).map((exp) => (
                <Card key={exp.id} hover onClick={() => router.push("/exports")}>
                  <CardContent className="pt-4 pb-4 flex items-center gap-3.5">
                    <div className="h-16 w-10 rounded-lg overflow-hidden bg-black border border-[var(--border-strong)] shrink-0">
                      <video
                        src={api.renderVideoUrl(exp.id)}
                        muted
                        playsInline
                        preload="metadata"
                        className="h-full w-full object-cover"
                      />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-semibold text-white truncate">
                        {exp.project_title || "Reel"} · v{exp.version_number ?? 1}
                      </p>
                      <p className="text-[11px] text-[var(--text-secondary)] truncate mt-0.5">
                        {exp.qa_report?.duration_s.toFixed(1)}s · {exp.qa_report?.width}×{exp.qa_report?.height}
                      </p>
                      <div className="mt-1.5 flex items-center gap-1.5">
                        <Badge tone="success">QA Passed</Badge>
                        {exp.qa_report?.cut_on_beat_ratio !== null && exp.qa_report?.cut_on_beat_ratio !== undefined && (
                          <Badge tone="violet">
                            {Math.round(exp.qa_report.cut_on_beat_ratio * 100)}% beat-sync
                          </Badge>
                        )}
                      </div>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
