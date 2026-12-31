"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { useLanguage } from "@/app/language";
import { getKnowledgeJob, listMaterials, processMaterial, uploadMaterial } from "@/lib/eduagent-api";
import type { KnowledgeJob, Material } from "@/lib/eduagent-api";
import { Feedback, PanelHeading, StatusPill } from "@/lib/ui";
import { MaterialSharing } from "./material-sharing";
import { EvidencePreview, RagDebug } from "./materials-evidence";
import type { EvidenceSelection } from "./materials-evidence";

function isActive(job?: KnowledgeJob) {
  return job?.status === "queued" || job?.status === "processing";
}

export function CourseMaterials({ courseId, materials, setMaterials }: {
  courseId: string;
  materials: Material[];
  setMaterials: (materials: Material[]) => void;
}) {
  const { t, label, errorText } = useLanguage();
  const [jobs, setJobs] = useState<Record<string, KnowledgeJob>>({});
  const [jobErrors, setJobErrors] = useState<Record<string, string>>({});
  const [starting, setStarting] = useState<string[]>([]);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [uploaded, setUploaded] = useState("");
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [selection, setSelection] = useState<EvidenceSelection>();
  const lifetime = useRef<AbortController | null>(null);

  const loadMaterials = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setListError("");
    try {
      const rows = await listMaterials(courseId, signal);
      if (!signal?.aborted) setMaterials(rows);
    } catch (error) {
      if (!signal?.aborted) setListError(error instanceof Error ? error.message : String(error));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [courseId, setMaterials]);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    void loadMaterials(controller.signal);
    return () => controller.abort();
  }, [loadMaterials]);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (!selectedFile) return;
    setUploading(true);
    setUploadError("");
    setUploaded("");
    try {
      const material = await uploadMaterial(courseId, selectedFile);
      setSelectedFile(null);
      form.reset();
      setUploaded(material.original_filename);
      await loadMaterials(lifetime.current?.signal);
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : String(error));
    } finally { setUploading(false); }
  }

  async function process(material: Material) {
    const signal = lifetime.current?.signal;
    const id = material.id;
    setStarting(rows => [...rows, id]);
    setJobErrors(previous => ({ ...previous, [id]: "" }));
    try {
      let job = await processMaterial(id);
      while (!signal?.aborted) {
        setJobs(previous => ({ ...previous, [id]: job }));
        if (!isActive(job)) {
          await loadMaterials(signal);
          return;
        }
        await new Promise<void>(resolve => window.setTimeout(resolve, 1500));
        if (signal?.aborted) return;
        job = await getKnowledgeJob(job.id);
      }
    } catch (error) {
      if (!signal?.aborted) setJobErrors(previous => ({ ...previous, [id]: error instanceof Error ? error.message : String(error) }));
    } finally {
      if (!signal?.aborted) setStarting(rows => rows.filter(value => value !== id));
    }
  }

  function openEvidence(value: EvidenceSelection) {
    setSelection(value);
    document.getElementById("material-evidence")?.scrollIntoView({ block: "nearest" });
  }

  return <div className="mt-4 space-y-4">
    <section className="ea-panel ea-panel-body">
      <PanelHeading title={t("Upload Material")} description={t("PDF, PPTX, DOCX, TXT or Markdown.")} />
      <form className="material-drop mt-3 flex flex-wrap items-center gap-3" onSubmit={upload}>
        <div className="min-w-0 flex-1">
          <input id="course-material-file" type="file" accept=".pdf,.pptx,.docx,.txt,.md,.markdown"
            aria-label={t("Choose file")} onChange={event => setSelectedFile(event.target.files?.[0] ?? null)}
            disabled={uploading} className="peer sr-only" />
          <label htmlFor="course-material-file" className="flex min-w-0 cursor-pointer items-center gap-3 peer-focus-visible:outline-2">
            <span className="ea-button ea-button--small">{t("Choose file")}</span>
            <span className="min-w-0 truncate text-sm text-slate-600">{selectedFile?.name ?? t("No file selected")}</span>
          </label>
        </div>
        <button type="submit" className="ea-button ea-button--primary" disabled={uploading || !selectedFile}>{t(uploading ? "Uploading..." : "Upload")}</button>
      </form>
      {(uploadError || uploaded) && <div className="mt-3">{uploadError ?
        <Feedback state="error" title={t("Upload failed")} detail={errorText(uploadError)} /> :
        <Feedback state="success" title={t("Material uploaded")} detail={uploaded} />}</div>}
    </section>
    <div className="material-grid">
      <section className="ea-panel ea-panel-body space-y-3">
        <PanelHeading title={t("Course Materials")}
          actions={<button type="button" className="ea-button ea-button--small" disabled={loading}
            onClick={() => void loadMaterials(lifetime.current?.signal)}>{t("Refresh")}</button>} />
        {listError && <Feedback state="error" title={t("Failed to load materials")} detail={errorText(listError)}
          action={<button type="button" className="ea-button" onClick={() => void loadMaterials(lifetime.current?.signal)}>{t("Retry")}</button>} />}
        {loading ? <Feedback state="loading" title={t("Loading materials...")} /> :
          !materials.length && !listError && <Feedback state="empty" title={t("No course materials yet.")} />}
        {!!materials.length && <ul>
          {materials.map(material => {
            const id = material.id;
            const job = jobs[id];
            const retry = !!jobErrors[id] || job?.status === "failed" || material.status === "failed";
            const active = starting.includes(id);
            const running = isActive(job) || material.status === "processing";
            return <li className="material-row space-y-2" key={id}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 space-y-1">
                  <p className="break-words text-sm font-semibold">{material.original_filename}</p>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <span>{label(material.source_type)}</span>
                    <StatusPill state={material.status}>{label(material.status)}</StatusPill>
                  </div>
                </div>
                {material.status === "ready" ?
                  <button type="button" className="ea-button ea-button--small" aria-pressed={selection?.material.id === id}
                    onClick={() => openEvidence({ material })}>{t("View Chunks")}</button> :
                  <button type="button" className="ea-button ea-button--small" disabled={active}
                    onClick={() => void process(material)}>{t(active ? "Processing..." : retry ? "Retry" : running ? "View processing progress" : "Process")}</button>}
              </div>
              {job && <div className="rounded-lg bg-slate-50 p-2">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-600">
                  <span>{label(job.status)}</span><span>{label(job.stage)}</span><span className="ea-mono">{Math.round(job.progress)}%</span>
                </div>
                <progress className="material-progress" aria-label={t("Processing progress")} max={100} value={job.progress} />
                {job.error_json && <details className="text-xs text-rose-800">
                  <summary className="cursor-pointer">{t("Processing error details")}</summary>
                  <pre className="ea-mono mt-1 max-h-40 overflow-auto whitespace-pre-wrap">{JSON.stringify(job.error_json, null, 2)}</pre>
                </details>}
              </div>}
              {jobErrors[id] && <Feedback state="error" title={t("Processing failed")} detail={errorText(jobErrors[id])} />}
              <MaterialSharing id={id} />
            </li>;
          })}
        </ul>}
      </section>
      <EvidencePreview key={selection ? selection.material.id + ":" + (selection.chunkId ?? "") : "empty"}
        selection={selection} />
    </div>
    <RagDebug courseId={courseId} materials={materials} onSelect={openEvidence} />
  </div>;
}
