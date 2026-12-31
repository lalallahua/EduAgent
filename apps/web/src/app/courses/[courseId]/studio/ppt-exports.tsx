import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import { useLanguage } from "@/app/language";
import { api, downloadFile } from "@/lib/studio-api";
import { Feedback, StatusPill } from "@/lib/ui";
import type { PptSelection } from "./ppt-preview";

type Variant = {
  id: string; name: string; status: string; filename: string; error: string | null;
  html_filename?: string | null;
};
type Job = { id: string; status: string; variants?: Variant[]; error: string | null };

const action = "ea-button";
const outlineForm = "course-ppt-outline";

export function PptExports({
  courseId, versionId, canGenerate, outlineEditor, onGenerate, queueError, onExportQueued, selection, onPreview,
  paperMode, modeDisabled, onPaperModeChange,
}: {
  courseId: string;
  versionId: string;
  canGenerate: boolean;
  outlineEditor?: ReactNode;
  onGenerate: () => void;
  queueError: string;
  onExportQueued: () => void;
  selection?: PptSelection;
  onPreview: (selection: PptSelection) => void;
  paperMode: boolean;
  modeDisabled: boolean;
  onPaperModeChange: (paper: boolean) => void;
}) {
  const { t, label, errorText, locale } = useLanguage();
  const [job, setJob] = useState<Job | null>();
  const [error, setError] = useState("");
  const [retrying, setRetrying] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    void api<Job | null>("/courses/" + courseId + "/versions/" + versionId + "/exports/pptx").then(value => {
      if (active) setJob(value);
    }).catch((err: Error) => {
      if (active) setLoadError(err.message);
    });
    return () => { active = false; };
  }, [courseId, versionId, attempt]);

  const id = job?.id;
  const pending = job?.status === "queued" || job?.status === "processing";
  const deck = job?.variants?.find(item => item.id === "eduagent-ppt" || item.id === "eduagent-paper-ppt")
    ?? job?.variants?.find(item => item.status === "success");
  const htmlFilename = deck?.html_filename;
  const courseAction = deck?.status === "success" ? "Regenerate PPT from outline" : "Generate PPT from outline";
  const generationDisabled = !canGenerate || job === undefined || pending || retrying;
  useEffect(() => {
    if (!id || !pending) return;
    let active = true;
    const timer = window.setInterval(() => {
      void api<Job>("/exports/" + id).then(value => {
        if (active) { setJob(value); setError(""); }
      }).catch((err: Error) => { if (active) setError(err.message); });
    }, 1500);
    return () => { active = false; window.clearInterval(timer); };
  }, [id, pending]);

  async function retryExport() {
    setRetrying(true);
    setError("");
    try {
      setJob(await api<Job>("/exports", "POST", {
        course_id: courseId, version_id: versionId, format: "pptx", locale,
      }));
      onExportQueued();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRetrying(false);
    }
  }

  return <section id="course-ppt" aria-labelledby="course-ppt-title" className="ea-panel ea-panel-body space-y-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 id="course-ppt-title" className="text-xl font-semibold">{t("Course PPT")}</h2>
        <p className="mt-1 text-sm text-slate-600">{t("Download editable PowerPoint slides or an offline HTML deck with speaker notes.")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={paperMode} disabled={modeDisabled}
            onChange={event => onPaperModeChange(event.target.checked)} />
          {t("Paper presentation")}
        </label>
        {outlineEditor && <button type="submit" form={outlineForm} className={action + " ea-button--primary"}
          disabled={generationDisabled}>
          {t(paperMode ? "Generate paper PPT" : courseAction)}
        </button>}
      </div>
    </div>
    {outlineEditor ? <form id={outlineForm} className="space-y-3 border-t border-slate-200 pt-4"
      onSubmit={event => {
        event.preventDefault();
        if (!generationDisabled) onGenerate();
      }}>{outlineEditor}</form> :
      <a href="#course-generation" className="ea-link text-sm">
        {t(paperMode ? "Choose paper materials and generate an outline" : "Generate an outline to create the PPT")}
      </a>}
    {loadError ? <Feedback state="error" title={t("Could not load PPT")} detail={errorText(loadError)}
      action={<button className={action} type="button" onClick={() => { setLoadError(""); setAttempt(value => value + 1); }}>{t("Retry")}</button>} /> :
      (job === undefined || pending || retrying) && <Feedback state="loading"
        title={t(pending || retrying ? "Generating PPT…" : "Loading PPT…")} />}
    {error && <Feedback state="error" title={errorText(error)} />}
    {!pending && !retrying && (queueError || job?.status === "failed") &&
      <Feedback state="error" title={t("PPT export failed")}
        detail={errorText(queueError || job?.error || deck?.error || "")}
        action={<button className={action} type="button" onClick={() => void retryExport()}>{t("Retry PPT export")}</button>} />}
    {job !== undefined && !deck && !retrying && !queueError &&
      <p className="text-sm text-slate-600">{t("PPT not generated")}</p>}
    {id && deck?.status === "success" && <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
      <span className="text-sm font-semibold">{t(deck.name)}</span>
      <StatusPill state={deck.status}>{label(deck.status)}</StatusPill>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={action} aria-label={t("Preview {name}", { name: t(deck.name) })}
          aria-pressed={selection?.jobId === id && selection?.skill === deck.id}
          onClick={() => onPreview({ jobId: id, skill: deck.id, name: t(deck.name) })}>{t("Preview")}</button>
        <button type="button" className={action}
          onClick={() => void downloadFile("/exports/" + id + "/file?skill=" + deck.id, deck.filename)
            .catch((err: Error) => setError(err.message))}>{t("Download {format}", { format: "PPTX" })}</button>
        {htmlFilename && <button type="button" className={action}
          onClick={() => void downloadFile("/exports/" + id + "/file?skill=" + deck.id + "&media=html", htmlFilename)
            .catch((err: Error) => setError(err.message))}>{t("Download {format}", { format: "HTML" })}</button>}
      </div>
    </div>}
  </section>;
}
