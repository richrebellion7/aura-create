"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, FolderKanban, Plus, Trash2 } from "lucide-react";
import { api, ProjectRecord } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Dialog } from "@/components/ui/Dialog";
import { Input, Textarea } from "@/components/ui/Input";
import { EmptyState, ErrorBanner, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

export default function WorkspaceIndexPage() {
  const router = useRouter();
  const { toast } = useToast();

  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [openNew, setOpenNew] = useState(false);
  const [title, setTitle] = useState("");
  const [brief, setBrief] = useState("");
  const [creating, setCreating] = useState(false);

  const loadProjects = useCallback(async () => {
    setError(null);
    try {
      const res = await api.listProjects();
      setProjects(res.projects);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load projects");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setCreating(true);
    try {
      const p = await api.createProject({ title: title.trim(), brief: brief.trim() });
      setOpenNew(false);
      router.push(`/workspace/${p.id}`);
    } catch (err) {
      toast({ title: "Create failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
      setCreating(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteProject(id);
      setProjects((prev) => prev.filter((p) => p.id !== id));
      toast({ title: "Project deleted", tone: "success" });
    } catch (err) {
      toast({ title: "Delete failed", description: err instanceof Error ? err.message : "Error", tone: "error" });
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Project Workspace</h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Open a reel project to chat with the Creative Director, preview 9:16 renders, and compare timeline versions.
          </p>
        </div>
        <Button onClick={() => setOpenNew(true)} icon={<Plus className="h-4 w-4" />}>
          New Project
        </Button>
      </div>

      {error && <ErrorBanner message={error} onRetry={loadProjects} />}

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          <Skeleton className="h-40" />
          <Skeleton className="h-40" />
          <Skeleton className="h-40" />
        </div>
      ) : projects.length === 0 ? (
        <EmptyState
          icon={<FolderKanban className="h-5 w-5" />}
          title="No projects yet"
          description="Create a new project or use Quick Create on My Studio to direct your first reel."
          action={
            <Button onClick={() => setOpenNew(true)} icon={<Plus className="h-4 w-4" />}>
              Create Project
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {projects.map((p) => (
            <Card key={p.id} hover onClick={() => router.push(`/workspace/${p.id}`)}>
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <CardTitle className="truncate">{p.title}</CardTitle>
                  <Badge tone={p.renders_count ? "success" : "neutral"}>
                    {p.renders_count ? `${p.renders_count} render(s)` : "New"}
                  </Badge>
                </div>
                <CardDescription className="line-clamp-2 min-h-[32px]">
                  {p.brief || "Ready for your creative brief"}
                </CardDescription>
              </CardHeader>
              <CardContent className="flex items-center justify-between pt-2 border-t border-[var(--border-subtle)] text-xs text-[var(--text-muted)]">
                <span className="font-mono">{p.versions_count ?? 0} versions</span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDelete(p.id);
                    }}
                    className="p-1.5 rounded-lg hover:bg-rose-500/15 hover:text-rose-300 cursor-pointer"
                    title="Delete project"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                  <span className="text-[#bca8ff] flex items-center gap-1 font-medium">
                    Enter <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={openNew} onClose={() => setOpenNew(false)} title="Create New Project">
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-[var(--text-secondary)]">Title</label>
            <Input placeholder="e.g. Goa Weekend Reel" value={title} onChange={(e) => setTitle(e.target.value)} required />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-[var(--text-secondary)]">Brief (optional)</label>
            <Textarea rows={3} placeholder="Describe the vibe, target length, and opening shot..." value={brief} onChange={(e) => setBrief(e.target.value)} />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setOpenNew(false)}>Cancel</Button>
            <Button type="submit" loading={creating}>Create & Open</Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
