"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Activity, Palette, Save, Sparkles, Upload, Wand2 } from "lucide-react";
import { api, JobRecord, ReferenceRecord, StyleBlueprint, subscribeToJob } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Input, Select } from "@/components/ui/Input";
import { EmptyState, ErrorBanner, ProgressBar, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

export default function ReferenceLabPage() {
  const { toast } = useToast();
  const fileRef = useRef<HTMLInputElement>(null);

  const [references, setReferences] = useState<ReferenceRecord[]>([]);
  const [blueprints, setBlueprints] = useState<StyleBlueprint[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [collectionName, setCollectionName] = useState("Travel Reels");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<JobRecord | null>(null);
  const [saving, setSaving] = useState(false);

  // Editable fields
  const [editName, setEditName] = useState("");
  const [editAvgShot, setEditAvgShot] = useState(2.5);
  const [editSat, setEditSat] = useState(1.0);
  const [editCon, setEditCon] = useState(1.0);
  const [editTemp, setEditTemp] = useState(0.0);
  const [editLut, setEditLut] = useState("crisp_natural");

  const loadRefs = useCallback(async () => {
    setError(null);
    try {
      const res = await api.listReferences();
      setReferences(res.references);
      setBlueprints(res.blueprints);
      if (res.blueprints.length > 0 && !selectedId) {
        setSelectedId(res.blueprints[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load references");
    } finally {
      setLoading(false);
    }
  }, [selectedId]);

  useEffect(() => {
    loadRefs();
  }, [loadRefs]);

  const activeBp = blueprints.find((b) => b.id === selectedId) || blueprints[0] || null;

  useEffect(() => {
    if (!activeBp) return;
    setEditName(activeBp.name);
    setEditAvgShot(activeBp.pacing.avg_shot_s);
    setEditSat(activeBp.color.saturation);
    setEditCon(activeBp.color.contrast);
    setEditTemp(activeBp.color.temperature);
    setEditLut(activeBp.color.lut_id || "crisp_natural");
  }, [activeBp]);

  const handleUploadRef = async (file: File) => {
    try {
      const res = await api.uploadReference(file, collectionName);
      setJob(res.job);
      toast({ title: "Extracting Style Blueprint", description: `Measuring shots, BPM & colour on ${file.name}`, tone: "info" });
      subscribeToJob(
        res.job.id,
        (j) => setJob(j),
        (done) => {
          setJob(null);
          if (done.status === "succeeded") {
            toast({ title: "Blueprint extracted", tone: "success" });
            loadRefs().then(() => {
              const newId = done.result?.blueprint_id as string | undefined;
              if (newId) setSelectedId(newId);
            });
          } else {
            toast({ title: "Extraction failed", description: done.error || "Error", tone: "error" });
          }
        }
      );
    } catch (err) {
      toast({ title: "Upload failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  const handleSaveBlueprint = async () => {
    if (!activeBp) return;
    setSaving(true);
    try {
      const updated = await api.updateBlueprint(activeBp.id, {
        name: editName,
        avg_shot_s: Number(editAvgShot),
        saturation: Number(editSat),
        contrast: Number(editCon),
        temperature: Number(editTemp),
        lut_id: editLut,
      });
      setBlueprints((prev) => prev.map((b) => (b.id === updated.id ? updated : b)));
      toast({ title: "Style Blueprint saved", tone: "success" });
    } catch (err) {
      toast({ title: "Save failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    } finally {
      setSaving(false);
    }
  };

  const handleSetCreatorProfile = async () => {
    if (!activeBp) return;
    try {
      await api.updateStyleProfile(activeBp);
      toast({ title: "Creator Style Profile updated", description: `Using "${activeBp.name}" as your default style.`, tone: "success" });
    } catch (err) {
      toast({ title: "Update failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Reference Lab</h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Extract measurable pacing, beat sync, and colour blueprints from reference reels using OpenCV, PySceneDetect & librosa.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <Input
            className="w-40"
            value={collectionName}
            onChange={(e) => setCollectionName(e.target.value)}
            placeholder="Collection"
          />
          <input
            ref={fileRef}
            type="file"
            accept="video/*"
            className="hidden"
            onChange={(e) => e.target.files?.[0] && handleUploadRef(e.target.files[0])}
          />
          <Button onClick={() => fileRef.current?.click()} icon={<Upload className="h-4 w-4" />}>
            Upload Reference MP4
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={loadRefs} />}
      {job && <ProgressBar progress={job.progress} stage={job.stage} onCancel={() => api.cancelJob(job.id)} />}

      {loading ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <Skeleton className="h-96" />
          <Skeleton className="h-96 lg:col-span-2" />
        </div>
      ) : blueprints.length === 0 ? (
        <EmptyState
          icon={<Wand2 className="h-5 w-5" />}
          title="No Style Blueprints yet"
          description="Upload a reference reel MP4 above to measure shot lengths, BPM, cut-on-beat ratio, and colour grading statistics."
          action={
            <Button onClick={() => fileRef.current?.click()} icon={<Upload className="h-4 w-4" />}>
              Upload Reference Reel
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Reference list */}
          <div className="space-y-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Extracted Blueprints ({blueprints.length})
            </h2>
            {blueprints.map((bp) => {
              const refMeta = references.find((r) => r.blueprint_id === bp.id);
              const selected = activeBp?.id === bp.id;
              return (
                <Card
                  key={bp.id}
                  hover
                  onClick={() => setSelectedId(bp.id)}
                  className={selected ? "border-[var(--accent-violet)] bg-[var(--accent-violet-soft)]/40" : ""}
                >
                  <CardContent className="pt-4 pb-4 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-white truncate">{bp.name}</p>
                      <Badge tone="violet">{bp.aspect_ratio}</Badge>
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)] font-mono">
                      avg {bp.pacing.avg_shot_s.toFixed(2)}s · {Math.round(bp.audio.bpm)} BPM · {Math.round(bp.audio.cut_on_beat_ratio * 100)}% on-beat
                    </p>
                    {refMeta && <Badge tone="neutral">{refMeta.collection}</Badge>}
                  </CardContent>
                </Card>
              );
            })}
          </div>

          {/* Blueprint Metrics & Editor */}
          {activeBp && (
            <div className="lg:col-span-2 space-y-5">
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <CardTitle className="text-base">{activeBp.name}</CardTitle>
                      <CardDescription>
                        Duration {activeBp.duration_s.toFixed(1)}s · {activeBp.pacing.shot_lengths_s.length} detected shots
                      </CardDescription>
                    </div>
                    <Button variant="secondary" size="sm" onClick={handleSetCreatorProfile} icon={<Sparkles className="h-3.5 w-3.5 text-[#bca8ff]" />}>
                      Set as Creator Profile
                    </Button>
                  </div>
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Pacing Metrics */}
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                    {[
                      { k: "Avg Shot", v: `${activeBp.pacing.avg_shot_s.toFixed(2)}s` },
                      { k: "Median Shot", v: `${activeBp.pacing.median_shot_s.toFixed(2)}s` },
                      { k: "Hook Length", v: `${activeBp.pacing.hook_s.toFixed(2)}s` },
                      { k: "Tempo", v: `${Math.round(activeBp.audio.bpm)} BPM` },
                      { k: "On-Beat Cuts", v: `${Math.round(activeBp.audio.cut_on_beat_ratio * 100)}%` },
                    ].map((m) => (
                      <div key={m.k} className="rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-subtle)] p-3">
                        <p className="text-[11px] text-[var(--text-muted)]">{m.k}</p>
                        <p className="text-base font-mono font-semibold text-white mt-0.5 tabular-nums">{m.v}</p>
                      </div>
                    ))}
                  </div>

                  {/* Shot Length Distribution Bars */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
                      <span className="flex items-center gap-1.5 font-medium">
                        <Activity className="h-3.5 w-3.5 text-[#bca8ff]" /> Shot Duration Rhythm
                      </span>
                      <span className="font-mono text-[11px] text-[var(--text-muted)]">seconds per shot</span>
                    </div>
                    <div className="h-24 rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-subtle)] p-3 flex items-end gap-2">
                      {activeBp.pacing.shot_lengths_s.map((len, i) => {
                        const maxLen = Math.max(...activeBp.pacing.shot_lengths_s, 1);
                        const hPct = Math.max(15, Math.round((len / maxLen) * 100));
                        return (
                          <div key={i} className="flex-1 flex flex-col items-center gap-1 h-full justify-end">
                            <div
                              className="w-full rounded-t-md bg-gradient-to-t from-[#7c5cff] to-[#a78bfa] transition-all"
                              style={{ height: `${hPct}%` }}
                              title={`Shot ${i + 1}: ${len.toFixed(2)}s`}
                            />
                            <span className="text-[10px] font-mono text-[var(--text-muted)]">{len.toFixed(1)}s</span>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {/* Transition Breakdown */}
                  <div className="space-y-2">
                    <p className="text-xs font-medium text-[var(--text-secondary)]">Transition Mix</p>
                    <div className="h-3 rounded-full overflow-hidden flex bg-white/[0.06]">
                      <div style={{ width: `${activeBp.transitions.cut}%` }} className="bg-[#7c5cff]" title={`Cut ${activeBp.transitions.cut}%`} />
                      <div style={{ width: `${activeBp.transitions.dissolve}%` }} className="bg-emerald-400" title={`Dissolve ${activeBp.transitions.dissolve}%`} />
                      <div style={{ width: `${activeBp.transitions.fade}%` }} className="bg-amber-400" title={`Fade ${activeBp.transitions.fade}%`} />
                    </div>
                    <div className="flex flex-wrap gap-4 text-[11px] font-mono text-[var(--text-muted)]">
                      <span>Hard Cut: {activeBp.transitions.cut}%</span>
                      <span>Dissolve: {activeBp.transitions.dissolve}%</span>
                      <span>Fade: {activeBp.transitions.fade}%</span>
                    </div>
                  </div>

                  {/* Editable Color & Pacing Controls */}
                  <div className="pt-4 border-t border-[var(--border-subtle)] space-y-4">
                    <div className="flex items-center gap-2 text-xs font-semibold text-white">
                      <Palette className="h-4 w-4 text-[#bca8ff]" /> Customize Blueprint Parameters
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                      <div className="space-y-1">
                        <label className="text-[11px] text-[var(--text-secondary)]">Blueprint Name</label>
                        <Input value={editName} onChange={(e) => setEditName(e.target.value)} />
                      </div>
                      <div className="space-y-1">
                        <label className="text-[11px] text-[var(--text-secondary)]">Target Avg Shot (s)</label>
                        <Input type="number" step="0.1" min="0.4" max="15" value={editAvgShot} onChange={(e) => setEditAvgShot(Number(e.target.value))} />
                      </div>
                      <div className="space-y-1">
                        <label className="text-[11px] text-[var(--text-secondary)]">Built-in LUT</label>
                        <Select value={editLut} onChange={(e) => setEditLut(e.target.value)}>
                          <option value="crisp_natural">crisp_natural</option>
                          <option value="golden_hour">golden_hour</option>
                          <option value="warm_film">warm_film</option>
                          <option value="teal_orange">teal_orange</option>
                        </Select>
                      </div>
                      <div className="space-y-1">
                        <label className="text-[11px] text-[var(--text-secondary)]">Saturation ({editSat.toFixed(2)})</label>
                        <Input type="number" step="0.05" min="0.5" max="1.8" value={editSat} onChange={(e) => setEditSat(Number(e.target.value))} />
                      </div>
                      <div className="space-y-1">
                        <label className="text-[11px] text-[var(--text-secondary)]">Contrast ({editCon.toFixed(2)})</label>
                        <Input type="number" step="0.05" min="0.7" max="1.5" value={editCon} onChange={(e) => setEditCon(Number(e.target.value))} />
                      </div>
                      <div className="space-y-1">
                        <label className="text-[11px] text-[var(--text-secondary)]">Temperature ({editTemp.toFixed(2)})</label>
                        <Input type="number" step="0.05" min="-1" max="1" value={editTemp} onChange={(e) => setEditTemp(Number(e.target.value))} />
                      </div>
                    </div>
                    <div className="flex justify-end">
                      <Button onClick={handleSaveBlueprint} loading={saving} icon={<Save className="h-4 w-4" />}>
                        Save Blueprint
                      </Button>
                    </div>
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
