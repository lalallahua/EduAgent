import { useLanguage } from "@/app/language";

export type CourseJob = {
  id:string; course_id:string; title:string; done:number; status:string; error?:string;
  outline?: {chapters: {title:string}[]};
};

const stages: Record<string, string> = {
  queued: "Queued", indexing: "Indexing your file", outline: "Planning your course…",
  draft: "Writing next chapter", cancelled: "Cancelled", failed: "Generation paused",
};

export function JobList({ jobs, busy, manage, enter }: {
  jobs: CourseJob[]; busy: boolean; enter: (id: string) => void;
  manage: (id: string, action: string) => void;
}) {
  const { t } = useLanguage();
  const visible = jobs.filter(job => job.status !== "completed");
  if (!visible.length) return null;
  return <section className="space-y-3" aria-live="polite">
    <h2 className="text-xl font-semibold">{t("Course queue")}</h2>
    {visible.map(({ id, title, status, outline, done, error }) => <article key={id} className="ea-panel ea-panel-body space-y-3">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-sm text-slate-600" role="status">{t(stages[status])} {error} {outline && ` · ${done} / ${outline.chapters.length}`}</p>
      {outline && <progress className="h-1.5 w-full accent-indigo-600" value={done} max={outline.chapters.length} />}
      <div className="flex gap-2">
        {done > 0 && <button className="ea-button ea-button--primary" disabled={busy} onClick={() => enter(id)}>{t("Start learning now")}</button>}
        {["failed", "cancelled"].includes(status)
          ? <button className="ea-button" disabled={busy} onClick={() => manage(id, "resume")}>{t("Continue generating")}</button>
          : <button className="ea-button" disabled={busy} onClick={() => manage(id, "cancel")}>{t("Cancel")}</button>}
      </div>
    </article>)}
  </section>;
}
