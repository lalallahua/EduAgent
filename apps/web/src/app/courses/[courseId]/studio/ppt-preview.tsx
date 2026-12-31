import { BackButton } from "@/app/back";
import Image from "next/image";
import { useEffect, useState } from "react";

import { useLanguage } from "@/app/language";
import { api, request } from "@/lib/studio-api";
import { Feedback } from "@/lib/ui";
import { requireOk } from "../../../../../../../packages/shared-types/src/workflow-api";

export type PptSelection = { jobId: string; skill: string; name: string };
type Slide = { number: number; title: string };

const button = "ea-button";

export function PptPreview({ selection, onClose }: { selection: PptSelection; onClose: () => void }) {
  const { t, errorText } = useLanguage();
  const [slides, setSlides] = useState<Slide[]>();
  const [number, setNumber] = useState(1);
  const [image, setImage] = useState<{ number: number; url: string }>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const root = "/exports/" + selection.jobId + "/preview";
  const skill = "?skill=" + encodeURIComponent(selection.skill);
  const current = slides?.[number - 1];

  useEffect(() => {
    if (slides) return;
    let active = true;
    void api<{ slides: Slide[] }>(root + skill).then(data => {
      if (active) setSlides(data.slides);
    }).catch((err: Error) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [root, skill, slides, attempt]);

  useEffect(() => {
    if (!current) return;
    let active = true;
    let url: string | undefined;
    void request(root + "/" + current.number + skill).then(async response => {
      await requireOk(response);
      const data = await response.blob();
      if (!active) return;
      url = URL.createObjectURL(data);
      setImage({ number: current.number, url });
    }).catch((err: Error) => { if (active) setError(err.message); });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [current, root, skill, attempt]);

  function goTo(page: number) {
    if (page === number) return;
    setError("");
    setImage(undefined);
    setNumber(page);
  }

  return <section id="course-stage" className="grid scroll-mt-4 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]" aria-label={t("PPT preview")}>
    <aside className="ea-panel ea-panel-body workspace-scene-list self-start">
      <h3 className="mb-3 font-semibold">{t("PPT slides")}</h3>
      <ol className="flex gap-1 overflow-x-auto lg:flex-col lg:overflow-visible">
        {slides?.map(slide => <li key={slide.number}>
          <button type="button" onClick={() => goTo(slide.number)} aria-current={number === slide.number ? "page" : undefined}
            className={"flex w-full min-w-28 items-start gap-2 rounded-lg px-3 py-2 text-left text-sm " +
              (number === slide.number ? "bg-[var(--ea-primary-soft)] font-medium text-[var(--ea-primary-hover)]" : "hover:bg-slate-100")}>
            <span className="shrink-0 tabular-nums text-slate-500">{slide.number}</span><span>{slide.title}</span>
          </button>
        </li>)}
      </ol>
    </aside>
    <article className="ea-panel ea-panel-body min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{selection.name} · {t("PPT preview")}</h2>
        <div className="flex flex-wrap items-center gap-2">
          <a href="#course-ppt" className={button}>{t("Course PPT")}</a>
          <BackButton label={t("Back to scene editor")} onBack={onClose} />
        </div>
      </div>
      {error ? <Feedback state="error" title={t("Could not load PPT preview")} detail={errorText(error)}
        action={<button type="button" className={button} onClick={() => { setError(""); setAttempt(value => value + 1); }}>{t("Retry")}</button>} /> :
        slides?.length === 0 ? <Feedback state="empty" title={t("No slides to preview")} /> :
          <div className="flex aspect-video w-full items-center justify-center overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
            {image?.number === number ? <Image unoptimized width={1440} height={810} src={image.url} alt={current?.title ?? ""} className="size-full object-contain" /> :
              <Feedback state="loading" title={t("Loading selected PPT preview…")} />}
          </div>}
      {Boolean(slides?.length) && <nav aria-label={t("PPT slides")} className="flex flex-wrap items-center justify-center gap-3 text-sm">
        <button className={button} type="button" disabled={number === 1} onClick={() => goTo(number - 1)}>{t("Previous slide")}</button>
        <p aria-live="polite">{t("Slide {page} of {total}", { page: number, total: slides?.length ?? 0 })}</p>
        <button className={button} type="button" disabled={number === slides?.length} onClick={() => goTo(number + 1)}>{t("Next slide")}</button>
      </nav>}
    </article>
  </section>;
}
