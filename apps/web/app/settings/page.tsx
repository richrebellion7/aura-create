"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Save, Sparkles, User } from "lucide-react";
import { api, Profile, StyleBlueprint, UsageSummary } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Input } from "@/components/ui/Input";
import { ErrorBanner, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

export default function SettingsPage() {
  const { toast } = useToast();

  const [profile, setProfile] = useState<Profile | null>(null);
  const [styleProfile, setStyleProfile] = useState<StyleBlueprint | null>(null);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [me, sp, us] = await Promise.all([
        api.getMe(),
        api.getStyleProfile(),
        api.getUsage(),
      ]);
      setProfile(me);
      setStyleProfile(sp);
      setUsage(us);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!profile) return;
    setSaving(true);
    try {
      const updated = await api.updateMe(profile);
      setProfile(updated);
      toast({ title: "Creator profile saved", tone: "success" });
    } catch (err) {
      toast({ title: "Save failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Settings</h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1">
          Manage your creator profile, default Style Profile, and measured AI token & render usage.
        </p>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading || !profile ? (
        <div className="space-y-4">
          <Skeleton className="h-56" />
          <Skeleton className="h-56" />
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Creator Profile */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <User className="h-4 w-4 text-[#bca8ff]" /> Creator Profile
              </CardTitle>
              <CardDescription>Used to personalize My Studio and Director defaults</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSave} className="space-y-4">
                <div className="space-y-1.5">
                  <label className="text-xs text-[var(--text-secondary)]">Name</label>
                  <Input value={profile.name} onChange={(e) => setProfile({ ...profile, name: e.target.value })} />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs text-[var(--text-secondary)]">Niche</label>
                  <Input value={profile.niche} onChange={(e) => setProfile({ ...profile, niche: e.target.value })} />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1.5">
                    <label className="text-xs text-[var(--text-secondary)]">Language</label>
                    <Input value={profile.language} onChange={(e) => setProfile({ ...profile, language: e.target.value })} />
                  </div>
                  <div className="space-y-1.5">
                    <label className="text-xs text-[var(--text-secondary)]">Default Reel Length (s)</label>
                    <Input
                      type="number"
                      min="10"
                      max="90"
                      value={profile.default_duration_s}
                      onChange={(e) => setProfile({ ...profile, default_duration_s: Number(e.target.value) })}
                    />
                  </div>
                </div>
                <div className="flex justify-end">
                  <Button type="submit" loading={saving} icon={<Save className="h-4 w-4" />}>
                    Save Profile
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          {/* Creator Style Profile & Usage */}
          <div className="space-y-6">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-[#bca8ff]" /> Creator Style Profile
                </CardTitle>
                <CardDescription>Default pacing and colour DNA applied when no reference is specified</CardDescription>
              </CardHeader>
              <CardContent>
                {styleProfile ? (
                  <div className="space-y-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-white">{styleProfile.name}</span>
                      <Badge tone="violet">{styleProfile.color.lut_id || "natural"}</Badge>
                    </div>
                    <p className="text-[var(--text-secondary)] font-mono">
                      avg_shot={styleProfile.pacing.avg_shot_s.toFixed(2)}s · bpm={Math.round(styleProfile.audio.bpm)} · sat={styleProfile.color.saturation.toFixed(2)}
                    </p>
                  </div>
                ) : (
                  <p className="text-xs text-[var(--text-muted)]">
                    No default Style Profile set yet. Extract a blueprint in Reference Lab and click &ldquo;Set as Creator Profile&rdquo;.
                  </p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Measured Cost & Usage</CardTitle>
                <CardDescription>Real Gemini token & USD tracking across your studio runs</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid grid-cols-3 gap-3 font-mono">
                  <div className="rounded-xl bg-[var(--bg-elevated)] p-3 border border-[var(--border-subtle)]">
                    <span className="text-[11px] text-[var(--text-muted)] block">Total Spend</span>
                    <span className="text-sm font-semibold text-white">${(usage?.total_cost_usd ?? 0).toFixed(5)}</span>
                  </div>
                  <div className="rounded-xl bg-[var(--bg-elevated)] p-3 border border-[var(--border-subtle)]">
                    <span className="text-[11px] text-[var(--text-muted)] block">Tokens</span>
                    <span className="text-sm font-semibold text-white">{usage?.total_tokens ?? 0}</span>
                  </div>
                  <div className="rounded-xl bg-[var(--bg-elevated)] p-3 border border-[var(--border-subtle)]">
                    <span className="text-[11px] text-[var(--text-muted)] block">Renders</span>
                    <span className="text-sm font-semibold text-white">{usage?.total_renders ?? 0}</span>
                  </div>
                </div>

                {usage && usage.records.length > 0 && (
                  <div className="max-h-40 overflow-y-auto space-y-1.5 text-xs font-mono">
                    {usage.records.slice(0, 10).map((r) => (
                      <div key={r.id} className="flex items-center justify-between text-[11px] py-1 border-b border-[var(--border-subtle)]">
                        <span className="text-[var(--text-secondary)] truncate">{r.kind} · {r.detail}</span>
                        <span className="text-[#bca8ff] shrink-0">${r.cost_usd.toFixed(6)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
