"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Film,
  Image as ImageIcon,
  Music,
  Search,
  Sparkles,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import { api, AssetRecord, JobRecord, subscribeToJob } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Card, CardContent } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { EmptyState, ErrorBanner, ProgressBar, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

export default function MediaVaultPage() {
  const { toast } = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [assets, setAssets] = useState<AssetRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "video" | "photo" | "audio" | "duplicates">("all");
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchActive, setSearchActive] = useState(false);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [ingestJob, setIngestJob] = useState<JobRecord | null>(null);
  const [dragging, setDragging] = useState(false);
  const [selected, setSelected] = useState<AssetRecord | null>(null);

  const loadAssets = useCallback(async () => {
    setError(null);
    try {
      const res = await api.listAssets();
      setAssets(res.assets);
      setSearchActive(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load media vault");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAssets();
  }, [loadAssets]);

  const handleFiles = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    if (files.length === 0) return;
    setUploadPct(1);
    try {
      const { job } = await api.uploadAssets(files, (pct) => setUploadPct(pct));
      setUploadPct(null);
      setIngestJob(job);
      toast({ title: `Uploaded ${files.length} file(s)`, description: "Running FFmpeg proxy, scene detection & Gemini analysis.", tone: "info" });
      subscribeToJob(
        job.id,
        (j) => setIngestJob(j),
        (done) => {
          setIngestJob(null);
          if (done.status === "succeeded") {
            toast({ title: "Media analysis complete", description: done.stage, tone: "success" });
            loadAssets();
          } else if (done.status === "failed") {
            toast({ title: "Ingest failed", description: done.error || "Unknown error", tone: "error" });
          }
        }
      );
    } catch (err) {
      setUploadPct(null);
      toast({ title: "Upload failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) {
      loadAssets();
      return;
    }
    setSearching(true);
    try {
      const res = await api.searchAssets(query.trim());
      setAssets(res.results);
      setSearchActive(true);
    } catch (err) {
      toast({ title: "Search failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    } finally {
      setSearching(false);
    }
  };

  const handleDelete = async (assetId: string) => {
    try {
      await api.deleteAsset(assetId);
      setAssets((prev) => prev.filter((a) => a.asset_id !== assetId));
      if (selected?.asset_id === assetId) setSelected(null);
      toast({ title: "Asset deleted", tone: "success" });
    } catch (err) {
      toast({ title: "Delete failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  const filtered = assets.filter((a) => {
    if (filter === "all") return true;
    if (filter === "duplicates") return Boolean(a.is_duplicate);
    return a.kind === filter;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Media Vault</h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Drag & drop clips, photos, and music. Analysed once and cached by SHA-256 content hash.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept="video/*,image/*,audio/*"
            className="hidden"
            onChange={(e) => e.target.files && handleFiles(e.target.files)}
          />
          <Button onClick={() => fileInputRef.current?.click()} icon={<UploadCloud className="h-4 w-4" />}>
            Upload Files
          </Button>
        </div>
      </div>

      {/* Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (e.dataTransfer.files.length) handleFiles(e.dataTransfer.files);
        }}
        onClick={() => fileInputRef.current?.click()}
        className={`rounded-2xl border border-dashed px-6 py-7 text-center transition-all cursor-pointer ${
          dragging
            ? "border-[#7c5cff] bg-[var(--accent-violet-soft)]"
            : "border-[var(--border-strong)] bg-[var(--bg-surface)]/60 hover:border-white/25"
        }`}
      >
        <UploadCloud className="h-6 w-6 text-[#bca8ff] mx-auto mb-2" />
        <p className="text-sm font-medium text-white">Drop videos, photos, or music tracks here</p>
        <p className="text-xs text-[var(--text-muted)] mt-1">
          MP4, MOV, JPG, PNG, MP3, WAV · Automatic PySceneDetect, librosa beat tracking & Gemini scene tagging
        </p>
      </div>

      {uploadPct !== null && <ProgressBar progress={uploadPct} stage={`Uploading batch (${uploadPct}%)...`} />}
      {ingestJob && (
        <ProgressBar
          progress={ingestJob.progress}
          stage={ingestJob.stage}
          onCancel={() => api.cancelJob(ingestJob.id)}
        />
      )}

      {/* Search & Filters */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <form onSubmit={handleSearch} className="flex items-center gap-2 flex-1 max-w-xl">
          <div className="relative flex-1">
            <Search className="h-4 w-4 text-[var(--text-muted)] absolute left-3.5 top-1/2 -translate-y-1/2" />
            <Input
              className="pl-10 pr-8"
              placeholder='Natural-language search (e.g. "beach sunset", "drone coast", "cafe")'
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {searchActive && (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  loadAssets();
                }}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-white cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          <Button type="submit" variant="secondary" loading={searching}>
            Search
          </Button>
        </form>

        <div className="flex items-center gap-1.5 bg-[var(--bg-surface)] p-1 rounded-xl border border-[var(--border-subtle)]">
          {(["all", "video", "photo", "audio", "duplicates"] as const).map((tab) => (
            <button
              key={tab}
              onClick={() => setFilter(tab)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition-colors cursor-pointer ${
                filter === tab
                  ? "bg-[var(--accent-violet-soft)] text-white border border-[var(--accent-violet-ring)]"
                  : "text-[var(--text-secondary)] hover:text-white"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={loadAssets} />}

      {loading ? (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-64" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={<Film className="h-5 w-5" />}
          title={searchActive ? "No matching clips found" : "Your Media Vault is empty"}
          description={
            searchActive
              ? "Try a broader visual description or clear your search filter."
              : "Upload travel clips, photos, or music tracks above—or load the Sample Travel Kit from My Studio."
          }
        />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
          {filtered.map((asset) => {
            const topScene = asset.scenes[0];
            const bestScore = asset.scenes.length
              ? Math.max(...asset.scenes.map((s) => s.analysis.aesthetic_score))
              : null;

            return (
              <Card key={asset.asset_id} hover onClick={() => setSelected(asset)} className="overflow-hidden flex flex-col">
                <div className="relative h-44 bg-black/70 overflow-hidden">
                  {asset.kind === "audio" ? (
                    <div className="h-full w-full flex flex-col items-center justify-center bg-gradient-to-br from-[#19152b] to-[#101018] p-4">
                      <Music className="h-8 w-8 text-[#bca8ff] mb-2" />
                      <p className="text-xs font-mono text-white">
                        {Math.round(asset.audio?.bpm ?? 0)} BPM · {asset.audio?.beat_times.length ?? 0} beats
                      </p>
                      <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
                        {(asset.audio?.duration ?? 0).toFixed(1)}s audio
                      </p>
                    </div>
                  ) : (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={api.thumbUrl(asset.asset_id)}
                      alt={asset.filename}
                      className="h-full w-full object-cover transition-transform duration-300 hover:scale-105"
                    />
                  )}

                  <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5">
                    <Badge tone="neutral" className="backdrop-blur-md bg-black/65">
                      {asset.kind === "video" && <Film className="h-3 w-3" />}
                      {asset.kind === "photo" && <ImageIcon className="h-3 w-3" />}
                      {asset.kind === "audio" && <Music className="h-3 w-3" />}
                      {asset.kind === "video"
                        ? `${asset.probe.duration.toFixed(1)}s`
                        : asset.kind === "photo"
                        ? `${asset.probe.width}×${asset.probe.height}`
                        : "audio"}
                    </Badge>
                    {asset.is_duplicate && (
                      <Badge tone="warning" className="backdrop-blur-md bg-amber-950/75">
                        <AlertTriangle className="h-3 w-3" /> Duplicate
                      </Badge>
                    )}
                  </div>

                  {bestScore !== null && (
                    <div className="absolute top-2.5 right-2.5">
                      <Badge tone="violet" className="backdrop-blur-md bg-black/70">
                        <Sparkles className="h-3 w-3" /> {bestScore.toFixed(1)}
                      </Badge>
                    </div>
                  )}
                </div>

                <CardContent className="pt-3.5 pb-4 flex-1 flex flex-col justify-between gap-2">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs font-semibold text-white truncate">{asset.filename}</p>
                      {asset.search_score !== undefined && (
                        <span className="text-[10px] font-mono text-[#bca8ff]">
                          {Math.round(asset.search_score * 100)}% match
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)] line-clamp-2 mt-1">
                      {topScene?.analysis.description ||
                        (asset.kind === "audio" ? "Beat-tracked music asset" : "Analysed asset")}
                    </p>
                  </div>

                  <div className="flex items-center justify-between pt-2 border-t border-[var(--border-subtle)] text-[11px] text-[var(--text-muted)]">
                    <span>
                      {asset.scenes.length} scene{asset.scenes.length === 1 ? "" : "s"} ·{" "}
                      {asset.probe.width}×{asset.probe.height}
                    </span>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDelete(asset.asset_id);
                      }}
                      className="p-1 rounded hover:bg-rose-500/15 hover:text-rose-300 cursor-pointer"
                      title="Delete asset"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* Scene Intelligence Inspector */}
      <Dialog
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected?.filename || "Asset"}
        description={
          selected
            ? `${selected.kind.toUpperCase()} · SHA-256 ${selected.content_hash.slice(0, 14)}… · ${selected.probe.width}×${selected.probe.height}`
            : undefined
        }
        maxWidth="max-w-3xl"
      >
        {selected && (
          <div className="space-y-5">
            {selected.kind === "video" && (
              <video
                src={api.assetMediaUrl(selected.asset_id)}
                controls
                className="w-full max-h-80 rounded-xl bg-black"
              />
            )}
            {selected.kind === "photo" && (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={api.assetMediaUrl(selected.asset_id)}
                alt={selected.filename}
                className="w-full max-h-80 object-contain rounded-xl bg-black"
              />
            )}
            {selected.kind === "audio" && (
              <audio src={api.assetMediaUrl(selected.asset_id)} controls className="w-full" />
            )}

            {selected.scenes.length > 0 && (
              <div className="space-y-3">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                  Detected Scenes & Gemini Analysis ({selected.scenes.length})
                </h4>
                {selected.scenes.map((sc) => (
                  <div
                    key={sc.scene_id}
                    className="rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)] p-4 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-mono text-[#bca8ff]">
                        {sc.start.toFixed(2)}s → {sc.end.toFixed(2)}s
                      </span>
                      <div className="flex items-center gap-1.5">
                        <Badge tone={sc.analysis.usable ? "success" : "error"}>
                          {sc.analysis.usable ? "Usable" : "Skip"}
                        </Badge>
                        <Badge tone="violet">Score {sc.analysis.aesthetic_score}/10</Badge>
                        <Badge>{sc.analysis.shot_type}</Badge>
                        <Badge>{sc.analysis.lighting}</Badge>
                      </div>
                    </div>
                    <p className="text-xs text-[var(--text-primary)] leading-relaxed">
                      {sc.analysis.description}
                    </p>
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {sc.analysis.objects.map((obj) => (
                        <span
                          key={obj}
                          className="text-[10px] px-2 py-0.5 rounded-md bg-white/[0.05] text-[var(--text-secondary)]"
                        >
                          {obj}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
