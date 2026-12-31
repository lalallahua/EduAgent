import { progressAt } from "./timeline";
import { useLesson } from "../preferences";
import { useCallback, useEffect, useEffectEvent, useImperativeHandle, useRef, useState } from "react";
import type { ReactNode, Ref } from "react";
import { createPortal } from "react-dom";
import { useLanguage } from "@/app/language";

export type PlaybackPosition = { paragraph: number; seconds: number };

export type LectureLoad = (path: string, data?: unknown, options?: {
  method?: "PATCH"; signal?: AbortSignal; keepalive?: boolean;
}) => Promise<Response>;

export type SlideNote = { id: string; title: string; page: number };

const button = "ea-button";
const beginning: PlaybackPosition = { paragraph: 0, seconds: 0 };

function readPosition(key: string, initial?: PlaybackPosition): PlaybackPosition {
  const saved = localStorage.getItem(key);
  return saved ? JSON.parse(saved) as PlaybackPosition : initial ?? beginning;
}

type Lecture = { paragraphs: string[]; edition?: string; durations?:number[] };
export type PreparedLecture = { url: string; result?: Lecture; error?: string };

export async function prepareLecture(load: LectureLoad, path: string, locale: string, signal?: AbortSignal): Promise<Lecture> {
  return (await load(path + "/prepare?locale=" + locale, {}, { signal })).json();
}

function useLecture(path: string, load: LectureLoad, voice: boolean, prepared?: PreparedLecture, nextPath?: string) {
  const {settings:{language:locale}}=useLesson();
  const saved = prepared?.url === path + "?locale=" + locale ? prepared : undefined;
  const [lecture, setLecture] = useState(saved?.result);
  const [error, setError] = useState(saved?.error ?? "");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!attempt && saved) return;
    const controller = new AbortController();
    const { signal } = controller;
    const request = voice ? prepareLecture(load, path, locale, signal)
      : load(path + "?locale=" + locale, undefined, { signal }).then(response => response.json() as Promise<Lecture>);
    void request.then(setLecture).catch((err: Error) => { if (!signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [path, attempt, load, locale, voice, saved]);

  const ready = !!lecture?.edition;
  useEffect(() => {
    if (!ready || !nextPath) return;
    const controller = new AbortController();
    void prepareLecture(load, nextPath, locale, controller.signal).catch(() => {
      // The slide shows a retry if its own preparation fails when opened.
    });
    return () => controller.abort();
  }, [ready, nextPath, load, locale]);

  return {
    durations: lecture?.durations,
    paragraphs: lecture?.paragraphs,
    edition: lecture?.edition,
    error,
    retry: () => { setError(""); setAttempt((value) => value + 1); },
  };
}

function NoteStatus({ error, retry }: { error: string; retry: () => void }) {
  const { t, errorText } = useLanguage();
  if (error) return <div className="space-y-2">
    <p role="alert" className="text-sm text-rose-800">{errorText(error)}</p>
    <button type="button" className={button} onClick={retry}>{t("Retry")}</button>
  </div>;
  return <p role="status" className="text-sm text-slate-600">{t("Preparing slide lecture…")}</p>;
}

function clock(seconds: number) {
  return Math.floor(seconds / 60) + ":" + String(Math.floor(seconds % 60)).padStart(2,"0");
}

type LectureAnchors = {
  chain:boolean;
  canResume: boolean;
  resume: () => Promise<boolean>;
  onParagraph?: (index: number) => void;
  onProgress?: (progress:number)=>void;
  save?: Ref<() => Promise<void>>;
  controlsHost?: HTMLElement | null;
  teacherHost?: HTMLElement | null;
  noticeHost?: HTMLElement | null;
  centerHost?: HTMLElement | null;
};

export function LecturePlayer({ classroomPath, sceneId, initial, load, interrupted, reflection, onDiscussion, onCheckpoint, prepared, nextSlide, teacherStyle, save,
  controlsHost, teacherHost, noticeHost, centerHost, onParagraph, onProgress, canResume, resume, chain }: LectureAnchors & {
  classroomPath: string; sceneId: string; initial?: PlaybackPosition; load: LectureLoad;
  interrupted: boolean; reflection: string|null; onDiscussion: (hint:boolean) => void; onCheckpoint?:()=>void;
  prepared?: PreparedLecture; nextSlide?: string; teacherStyle: string;
}) {
  const { t, errorText } = useLanguage();
  const {settings}=useLesson();
  const locale=settings.language;
  const url = classroomPath + "/lectures/" + sceneId;
  const languageQuery = "?locale=" + locale;
  const positionKey = "eduagent.lecture" + classroomPath + "/" + sceneId + ":" + locale;
  const [selection, setSelection] = useState(() => readPosition(positionKey, initial).paragraph);
  const { paragraphs, durations=[], edition, error: notesError, retry: retryNotes } = useLecture(url, load, true, prepared,
    nextSlide ? classroomPath + "/lectures/" + nextSlide : undefined);
  const [invitation, setInvitation] = useState(false);
  const [autoPlaying, setAutoPlaying] = useState(chain && !interrupted);
  if(interrupted && autoPlaying) setAutoPlaying(false);
  const [audioError, setAudioError] = useState("");
  const [localOnly, setLocalOnly] = useState(false);
  const player = useRef<HTMLAudioElement>(null);
  const [elapsed, setElapsed] = useState(0);
  const offsets = [0];
  for (const length of durations) offsets.push(offsets[offsets.length-1]+length);
  const duration=offsets[offsets.length-1];
  useEffect(()=>{if(player.current)player.current.playbackRate=settings.speed},[settings.speed]);
  const position = useRef<PlaybackPosition | null>(null);
  const changed = useRef(false);
  const lastSync = useRef(0);
  const queued = useRef(Promise.resolve());
  const discussionKey = positionKey + ":discussion";
  const selected = paragraphs ? Math.min(selection, paragraphs.length - 1) : selection;
  const audioSource = edition ? "/api/eduagent" + url + "/audio/" + selected + languageQuery + "&edition=" + edition + "&teacher_style=" + teacherStyle : undefined;

  const syncPosition = useCallback((next: PlaybackPosition) => {
    lastSync.current = Date.now();
    queued.current = queued.current.then(async () => {
      try {
        await load(classroomPath + "/player", { scene_id: sceneId, locale, ...next },
          { method: "PATCH", keepalive: true });
        if (position.current === next) changed.current = false;
        setLocalOnly(false);
      } catch {
        setLocalOnly(true);
      }
    });
  }, [classroomPath, sceneId, locale, load]);

  useImperativeHandle(save, () => async () => {
    player.current?.pause();
    await queued.current;
    if (position.current && changed.current) {
      await load(classroomPath + "/player", { scene_id: sceneId, locale, ...position.current }, { method: "PATCH" });
      changed.current = false;
    }
  }, [classroomPath, load, locale, sceneId]);

  useEffect(() => {
    const flush = () => {
      if (changed.current && position.current) syncPosition(position.current);
    };
    window.addEventListener("pagehide", flush);
    return () => {
      window.removeEventListener("pagehide", flush);
      flush();
    };
  }, [syncPosition]);

  useEffect(() => { onParagraph?.(selected); }, [selected, onParagraph]);
  const length=durations[selected];
  useEffect(()=>{onProgress?.(progressAt(elapsed,length))},[elapsed,length,onProgress]);

  function remember(next: PlaybackPosition, immediate = false) {
    const previous = position.current;
    if (previous?.paragraph === next.paragraph && previous.seconds === next.seconds) {
      if (immediate && changed.current) syncPosition(previous);
      return;
    }
    position.current = next;
    changed.current = true;
    localStorage.setItem(positionKey, JSON.stringify(next));
    if (immediate || Date.now() - lastSync.current > 5000) syncPosition(next);
  }

  function jump(index: number) {
    if (index === selected) return;
    setElapsed(0);
    setSelection(index);
    setAudioError("");
    remember({ paragraph: index, seconds: 0 }, true);
  }

  const syncPlayback = useEffectEvent(() => {
    const audio = player.current;
    if (!audio) return;
    if (autoPlaying) {
      if (audio.error) audio.load();
      void audio.play().catch((error: DOMException) => {
        if (error.name !== "AbortError") setAutoPlaying(false);
      });
    } else {
      audio.pause();
    }
  });
  useEffect(() => { syncPlayback(); }, [audioSource, autoPlaying]);

  async function togglePlayback() {
    if (interrupted && !await resume()) return;
    setAudioError("");
    if (!autoPlaying && player.current?.ended && selected===durations.length-1) jump(0);
    setAutoPlaying(!autoPlaying);
  }

  const label = t(autoPlaying ? "Pause lecture" : "Play lecture");
  const control = <button type="button" className="room-icon lecture-play" disabled={!edition || (interrupted && !canResume)}
    aria-label={label} title={label} aria-pressed={autoPlaying} onClick={togglePlayback}>
    <svg aria-hidden="true" viewBox="0 0 24 24">
      <path fill="currentColor" stroke="none" d={autoPlaying ? "M5 4h5v16H5zM14 4h5v16h-5z" : "M6 3v18l15-9z"}/>
    </svg>
  </button>;
  const pageTime = (offsets[selected]??0)+elapsed;
  const transport = <>{control}<time>{clock(pageTime)}</time>
    <input type="range" aria-label={t("Lecture audio")} min={0} max={duration} step="any" value={pageTime}
      disabled={!duration || interrupted} onChange={e=>{
        const time=e.currentTarget.valueAsNumber;
        const index=Math.min(offsets.findLastIndex(start=>start<=time),durations.length-1);
        const seconds=time-offsets[index];
        if(index===selected) player.current!.currentTime=seconds;
        else setSelection(index);
        setInvitation(false);
        setElapsed(seconds);
        remember({paragraph:index,seconds});
      }}/>
    <time>{duration ? clock(duration) : "–:––"}</time></>;
  const notice = invitation || audioError ? <div className="space-y-2">
    {invitation && <div className="space-y-2 rounded-lg bg-emerald-50 p-3 text-sm">
      <p>{reflection}</p>
      <div className="flex gap-2">
        {[true,false].map(hint=><button key={String(hint)} type="button" className={button} onClick={() => {
          localStorage.setItem(discussionKey, "seen");
          setInvitation(false);
          onDiscussion(hint);
        }}>{t(hint?"Ask the assistant":"Join discussion")}</button>)}
        <button type="button" className={button} onClick={() => {
          localStorage.setItem(discussionKey, "seen");
          setInvitation(false);
          if(settings.continuous)window.dispatchEvent(new Event("edu:advance"));
        }}>{t("Skip discussion")}</button>
      </div>
    </div>}
    {audioError && <p role="alert" className="text-sm text-rose-800">{errorText(audioError)}</p>}
  </div> : null;

  const playback = <>
    {audioSource && <audio key={audioSource} ref={player} hidden
      src={audioSource} preload="auto" aria-label={t("Lecture audio")}
      onLoadedMetadata={(event) => {
        const audio = event.currentTarget;
        audio.playbackRate=settings.speed;
        const saved = position.current ?? readPosition(positionKey, initial);
        if (saved.paragraph === selected) audio.currentTime = Math.min(saved.seconds,audio.duration);
        setElapsed(audio.currentTime);
        setAudioError("");
      }}
      onTimeUpdate={(event) => {
        setElapsed(event.currentTarget.currentTime);
        if (event.currentTarget.played.length && (position.current?.paragraph ?? selected) === selected) {
          remember({ paragraph: selected, seconds: event.currentTarget.currentTime });
        }
      }}
      onPause={(event) => {
        if (!event.currentTarget.played.length || (position.current?.paragraph ?? selected) !== selected) return;
        remember({ paragraph: selected, seconds: event.currentTarget.currentTime }, true);
        if (!event.currentTarget.ended) setAutoPlaying(false);
      }}
      onError={() => { setAudioError("Unable to play this lecture paragraph"); setAutoPlaying(false); }}
      onEnded={(event) => {
        if (autoPlaying && paragraphs && selected + 1 < paragraphs.length) jump(selected + 1);
        else {
          setAutoPlaying(false);
          remember({ paragraph: selected, seconds: event.currentTarget.currentTime }, true);
          if (onCheckpoint && !localStorage.getItem(discussionKey)) {
            localStorage.setItem(discussionKey,"seen");
            onCheckpoint();
          } else if (reflection && !localStorage.getItem(discussionKey)) setInvitation(true);
          else if(settings.continuous && autoPlaying) window.dispatchEvent(new Event("edu:advance"));
        }
      }} />}
    {notice}
  </>;


  return <section className="space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
    {teacherHost && createPortal(<>
      <strong>{t("AI Teacher")}</strong>
      <p key={selected}>{paragraphs?.[selected]}</p>
    </>, teacherHost)}
    {centerHost && createPortal(control, centerHost)}
    {controlsHost && createPortal(transport, controlsHost)}
    {noticeHost ? createPortal(edition ? playback : <NoteStatus error={notesError} retry={retryNotes} />, noticeHost)
      : edition ? playback : <NoteStatus error={notesError} retry={retryNotes} />}
    {paragraphs && <>
      {localOnly && <p role="status" className="text-xs text-slate-600">{t("Playback position saved in this browser.")}</p>}
      <ol className="space-y-2">
        {paragraphs.map((paragraph, index) => (
          <li key={index}>
            <button type="button" aria-current={index === selected ? "step" : undefined}
              className={"w-full rounded-lg border px-3 py-2 text-left text-sm leading-relaxed " +
                (index === selected ? "border-indigo-300 bg-indigo-50 text-indigo-950" : "border-slate-200 bg-white hover:bg-slate-50")}
              onClick={() => jump(index)}>
              {paragraph}
            </button>
          </li>
        ))}
      </ol>
    </>}
  </section>;
}


function ArchivedLecture({ classroomPath, slide, load }: {
  classroomPath: string; slide: SlideNote; load: LectureLoad;
}) {
  const url = classroomPath + "/lectures/" + slide.id;
  const { paragraphs, error, retry } = useLecture(url, load, false);
  if (!paragraphs) return <NoteStatus error={error} retry={retry} />;
  return <ol className="space-y-3 text-sm text-slate-700">
    {paragraphs.map((paragraph, index) => <li key={index}>
      <p className="whitespace-pre-wrap leading-relaxed">{paragraph}</p>
    </li>)}
  </ol>;
}

function ReadOnlySlideNote({ classroomPath, slide, load }: {
  classroomPath: string; slide: SlideNote; load: LectureLoad;
}) {
  const { t } = useLanguage();
  const {settings:{language:locale}}=useLesson();
  const [open, setOpen] = useState(false);
  return <details className="rounded-lg border border-slate-200"
    onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer px-3 py-2 text-sm font-medium">
      {t("Slide {number}", { number: slide.page })} · {slide.title}
    </summary>
    {open && <div className="border-t border-slate-100 px-3 py-3">
      <ArchivedLecture key={locale} classroomPath={classroomPath} slide={slide} load={load} />
    </div>}
  </details>;
}

export function ClassroomNotes({ classroomPath, slides, current, initial, load, interrupted, reflection,
  onDiscussion, onCheckpoint, children, prepared, teacherStyle, save, controlsHost, teacherHost, noticeHost, centerHost, onParagraph, onProgress, canResume, resume, chain }: LectureAnchors & {
  classroomPath: string; slides: SlideNote[]; current?: SlideNote;
  initial?: PlaybackPosition; load: LectureLoad; children?: ReactNode;
  prepared?: PreparedLecture; teacherStyle: string;
  interrupted: boolean; reflection: string|null; onDiscussion: (hint:boolean) => void; onCheckpoint?:()=>void;
}) {
  const { t } = useLanguage();
  const {settings:{language:locale}}=useLesson();
  if (!slides.length) return <p className="text-sm text-slate-600">{t("This course has no slide notes.")}</p>;
  return <div className="space-y-3">
    {slides.map((slide) => slide.id === current?.id ? (
      <section key={slide.id} className="space-y-3 rounded-lg border border-indigo-200 p-3">
        <h3 className="text-sm font-semibold text-indigo-800" aria-current="page">
          {t("Slide {number}", { number: slide.page })} · {current.title}
        </h3>
        <LecturePlayer key={classroomPath + "/" + slide.id + ":" + locale + ":" + teacherStyle} classroomPath={classroomPath}
          save={save} prepared={prepared} teacherStyle={teacherStyle} nextSlide={slides.find(item => item.page === slide.page + 1)?.id}
          sceneId={slide.id} initial={initial} load={load} interrupted={interrupted} canResume={canResume} resume={resume} chain={chain}
          onParagraph={onParagraph} onProgress={onProgress} reflection={reflection} onDiscussion={onDiscussion} onCheckpoint={onCheckpoint} controlsHost={controlsHost} teacherHost={teacherHost} noticeHost={noticeHost} centerHost={centerHost} />
        {children}
      </section>
    ) : <ReadOnlySlideNote key={slide.id} classroomPath={classroomPath} slide={slide} load={load} />)}
  </div>;
}
