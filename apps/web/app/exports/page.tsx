"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Check, Copy, Download, Info, Share2, Sparkles } from "lucide-react";
import { api, RenderRecord } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Textarea } from "@/components/ui/Input";
import { EmptyState, ErrorBanner, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

export default function PublishingHubPage() {
  const { toast } = useToast();
  const videoRef = useRef<HTMLVideoElement>(null);

  const [exportsList, setExportsList] = useState<RenderRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [caption, setCaption] = useState("");
  const [hashtags, setHashtags] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generatingCopy, setGeneratingCopy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [coverDataUrl, setCoverDataUrl] = useState<string | null>(null);

  const loadExports = useCallback(async () => {
    setError(null);
    try {
      const res = await api.listExports();
      setExportsList(res.exports);
      if (res.exports.length > 0 && !selectedId) {
        setSelectedId(res.exports[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load exports");
    } finally {
      setLoading(false);
    }
  }, [selectedId]);

  useEffect(() => {
    loadExports();
  }, [loadExports]);

  const active = exportsList.find((e) => e.id === selectedId) || exportsList[0] || null;

  useEffect(() => {
    if (!active) return;
    setCaption(active.caption || "");
    setHashtags((active.hashtags || []).map((h) => (h.startsWith("#") ? h : `#${h}`)).join(" "));
    setCoverDataUrl(null);
  }, [active]);

  const handleGenerateCopy = async () => {
    if (!active) return;
    setGeneratingCopy(true);
    try {
      const updated = await api.generateExportCopy(active.id);
      setExportsList((prev) => prev.map((e) => (e.id === updated.id ? updated : e)));
      setCaption(updated.caption);
      setHashtags(updated.hashtags.map((h) => (h.startsWith("#") ? h : `#${h}`)).join(" "));
      toast({ title: "Caption & hashtags generated", tone: "success" });
    } catch (err) {
      toast({ title: "Failed to generate copy", description: err instanceof Error ? err.message : "Error", tone: "error" });
    } finally {
      setGeneratingCopy(false);
    }
  };

  const handleCopyAll = async () => {
    const full = `${caption}\n\n${hashtags}`.trim();
    await navigator.clipboard.writeText(full);
    setCopied(true);
    toast({ title: "Caption & hashtags copied", tone: "success" });
    setTimeout(() => setCopied(false), 2000);
  };

  const captureCoverFrame = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    setCoverDataUrl(canvas.toDataURL("image/jpeg", 0.92));
    toast({ title: "Cover frame captured", description: `At ${video.currentTime.toFixed(2)}s`, tone: "success" });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Publishing Hub</h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1">
          Preview QA-passed MP4 reels, capture your cover frame, generate Instagram copy, and download your export pack.
        </p>
      </div>

      {error && <ErrorBanner message={error} onRetry={loadExports} />}

      {loading ? (
        <Skeleton className="h-[520px]" />
      ) : exportsList.length === 0 ? (
        <EmptyState
          icon={<Share2 className="h-5 w-5" />}
          title="No exports ready yet"
          description="Generate and render a reel inside Project Workspace first. All QA-passed MP4s appear here."
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Export Selector */}
          <div className="lg:col-span-3 space-y-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Rendered Reels ({exportsList.length})
            </h2>
            {exportsList.map((exp) => (
              <Card
                key={exp.id}
                hover
                onClick={() => setSelectedId(exp.id)}
                className={active?.id === exp.id ? "border-[var(--accent-violet)] bg-[var(--accent-violet-soft)]/40" : ""}
              >
                <CardContent className="pt-4 pb-4 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-white truncate">
                      {exp.project_title || "Reel"} · v{exp.version_number ?? 1}
                    </p>
                    <Badge tone="success">QA Pass</Badge>
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)] truncate">{exp.summary}</p>
                  <p className="text-[10px] font-mono text-[var(--text-muted)]">
                    {exp.qa_report?.width}×{exp.qa_report?.height} · {exp.qa_report?.duration_s.toFixed(1)}s
                  </p>
                </CardContent>
              </Card>
            ))}
          </div>

          {/* Preview + Pack */}
          {active && (
            <div className="lg:col-span-9 grid grid-cols-1 md:grid-cols-12 gap-6">
              <Card className="md:col-span-5 flex flex-col items-center justify-center p-6 gap-4">
                <div className="w-[245px] aspect-[9/16] rounded-[24px] border-4 border-white/10 bg-black overflow-hidden shadow-2xl">
                  <video
                    ref={videoRef}
                    key={active.id}
                    src={api.renderVideoUrl(active.id)}
                    controls
                    crossOrigin="anonymous"
                    className="h-full w-full object-cover"
                  />
                </div>
                <div className="flex flex-wrap gap-2 justify-center">
                  <Button variant="secondary" size="sm" onClick={captureCoverFrame}>
                    Capture Cover Frame
                  </Button>
                  <a href={api.renderVideoUrl(active.id, true)} download>
                    <Button size="sm" icon={<Download className="h-3.5 w-3.5" />}>
                      Download MP4
                    </Button>
                  </a>
                </div>
              </Card>

              <Card className="md:col-span-7">
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <CardTitle>Export Pack</CardTitle>
                      <CardDescription>Copy caption & hashtags or pick a cover frame from the player</CardDescription>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={generatingCopy}
                      onClick={handleGenerateCopy}
                      icon={<Sparkles className="h-3.5 w-3.5 text-[#bca8ff]" />}
                    >
                      Generate with Gemini
                    </Button>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-[var(--text-secondary)]">Caption</label>
                    <Textarea rows={4} value={caption} onChange={(e) => setCaption(e.target.value)} placeholder="Write or generate an Instagram Reels caption..." />
                  </div>
                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-[var(--text-secondary)]">Hashtags</label>
                    <Textarea rows={2} value={hashtags} onChange={(e) => setHashtags(e.target.value)} placeholder="#travel #reels #goldenhour" />
                  </div>

                  <div className="flex items-center justify-between gap-3">
                    <Button variant="secondary" onClick={handleCopyAll} icon={copied ? <Check className="h-4 w-4 text-emerald-400" /> : <Copy className="h-4 w-4" />}>
                      {copied ? "Copied!" : "Copy Caption & Hashtags"}
                    </Button>
                    {coverDataUrl && (
                      <a href={coverDataUrl} download={`cover-${active.id.slice(0, 8)}.jpg`}>
                        <Button variant="ghost" size="sm" icon={<Download className="h-3.5 w-3.5" />}>
                          Save Cover JPG
                        </Button>
                      </a>
                    )}
                  </div>

                  {coverDataUrl && (
                    <div className="pt-2">
                      <p className="text-[11px] text-[var(--text-muted)] mb-1.5">Captured Cover Preview</p>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={coverDataUrl} alt="Cover preview" className="h-28 rounded-xl border border-[var(--border-strong)] object-cover" />
                    </div>
                  )}

                  <div className="rounded-xl bg-[var(--accent-violet-soft)]/50 border border-[var(--accent-violet-ring)] p-3.5 flex items-start gap-2.5 text-xs text-[var(--text-secondary)]">
                    <Info className="h-4 w-4 text-[#bca8ff] shrink-0 mt-0.5" />
                    <span>
                      Audio licensing safe: this MP4 uses only your uploaded/licensed audio. You can layer trending platform audio directly inside Instagram after upload.
                    </span>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
