"use client";

import { TraceLab, type TraceSpec } from "./trace-lab";
import { Slide, type SlideElement, type SlideContent } from "./slide";
import { SceneRail } from "./scene-rail";
import { TutorFace } from "../illustrations";
import { BackButton, useBack } from "../back";
import { LessonSummary, CourseNote } from "./lesson-summary";
import { JobList, type CourseJob } from "./jobs";
import { request } from "@/lib/studio-api";
import { useRouter, useSearchParams } from "next/navigation";
import { useLanguage } from "@/app/language";

import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { Lesson, useProfile, useLesson } from "../preferences";
import { useActivity } from "./activity";
import { useEffectEvent } from "react";
import { Feedback } from "../../../../../packages/ui/src/components";
import { readEvents, requireOk } from "../../../../../packages/shared-types/src/workflow-api";
import { BoardAction, CourseGenerator, Interactive, ProjectPanel, Speak, teacherStyles, VoiceInput, Whiteboard } from "./course-features";
import type { GenerationPhase, TeacherStyle } from "./course-features";
import { Quiz } from "./quiz";
import { ClassroomNotes, prepareLecture } from "./lecture-player";
import { BoardPlayer } from "./board-player";
import { ProjectWorkspace } from "./project-workspace";
import { RgbLab, RgbProject } from "./rgb-lab";
import type { Channels } from "./rgb-lab";
import type { PlaybackPosition, PreparedLecture, SlideNote } from "./lecture-player";

type Question = { id: string; type: string; stem: string; options: string[]; explanation?: string };
type Scene = { id: string; title: string; type: string; payload: SlideContent & {
  narration?: string; questions?: Question[]; html?: string;
  initial_state?: Record<string, unknown>; topic?: string; goal?: string; learning_phase?: string;
  state_contract?: { activity?: string } | TraceSpec; rubric?: { runtime?: string; workspace?: object };
} };
type Session = {
  id: string; title: string; version_id: string; scene: Scene | null; status: string; scene_index: number; scene_count: number; pending: boolean;
  progress: Record<string, { answered: Record<string, boolean>; interaction?: Record<string, unknown> }>;
  last_seq: number;
  player_state: Record<string, PlaybackPosition | boolean | string>;
  initiative?:{trigger:string;topic:string;initiator:string}|null;
  teacher_style: TeacherStyle; interactive:boolean; reflection:string|null; language:"zh-CN"|"en"|null;
  slides: SlideNote[];
  destinations?:{interactive?:string;pbl?:string;slide?:string};
};
type ClassroomTab = "notes" | "conversation";

type ResumeInfo = Pick<Session, "id" | "title" | "version_id" | "status" | "scene_index"> & { message_count: number; untouched: boolean };
type Evidence = { evidence_id: string; page_no: number | null; section: string | null; text: string; source_url?: string };
type ClassroomEvent = {
  seq: number; type: string; trace_id: string; actor: { type: string };
  payload: { attempt_id?:string; proactive?:boolean; speaker_id?:string; director?:{action:string;tool:string;reason:string}; step?:string; scene_id?:string; kind?: string; text?: string; answer?: string | string[]; message?: string; reason?: string;
    target_concept?: string; action?: string; evidence?: Evidence[]; correct?: boolean | null;
    x?: number; y?: number; scene_index?: number; persona?: string;
    cue?: { prompt?: string; options?: string[] }; closed?: boolean;
    actionName?: string; params?: { parameter?:number; step?:number; elementId?: string; text?: string; content?: string; x?: number; y?: number;
      startX?: number; startY?: number; endX?: number; endY?: number; color?: string; width?: number; height?: number;
      fontSize?: number; style?: string }; };
};

const primary = "ea-button ea-button--primary";
const secondary = "ea-button";
const roles: Record<string, string> = { teacher: "AI Teacher", ta: "AI Teaching Assistant", classmate: "AI Classmate", student: "You" };

async function load(path: string, data?: unknown, options?: {
  method?: "PATCH"; signal?: AbortSignal; keepalive?: boolean;
}) {
  return requireOk(await request(path, options?.method ?? (data ? "POST" : "GET"), data, options));
}

function Citation({ source, path }: { source: Evidence; path: string }) {
  const { t, locale, errorText } = useLanguage();
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open || source.page_no == null) return;
    let active = true;
    let objectUrl = "";
    void load(path + "/sources/" + source.evidence_id).then(response => response.blob()).then(blob => {
      if (active) { objectUrl = URL.createObjectURL(blob); setUrl(objectUrl); }
    }).catch((err: Error) => { if (active) setError(err.message); });
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [open, path, source.evidence_id, source.page_no]);
  return <details className="mt-2 text-xs" onToggle={e => { setOpen(e.currentTarget.open); setUrl(""); setError(""); }}>
    <summary>{t("Source")}{source.page_no != null && " · " + t("Page {page}", { page: source.page_no })}</summary>
    <p>{source.text}</p>
    {url && <a target="_blank" rel="noreferrer" href={url + "#page=" + source.page_no}>{locale === "zh-CN" ? "打开 PDF 原页" : "Open source page"}</a>}
    {source.source_url && /^https?:\/\//i.test(source.source_url) && <a target="_blank" rel="noreferrer"
      href={source.source_url}>{locale === "zh-CN" ? "打开来源网页" : "Open source website"}</a>}
    {error && <p>{errorText(error)}</p>}
  </details>;
}

function ResumeDialog({ progress, busy, error, continueCourse, restart, dismiss }: {
  progress: ResumeInfo; busy: boolean; error: string; continueCourse: () => void; restart: () => void; dismiss: () => void;
}) {
  const { t, errorText } = useLanguage();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);

  return <dialog ref={dialog} aria-labelledby="resume-title"
    className="fixed inset-0 m-auto max-h-[90vh] w-[calc(100%-2rem)] max-w-md rounded-xl border border-slate-200 bg-white p-6 text-slate-950 shadow-xl backdrop:bg-slate-900/45"
    onCancel={(event) => { event.preventDefault(); if (!busy) dismiss(); }}>
    <div className="space-y-4">
      <div className="flex items-center gap-3"><BackButton disabled={busy} onBack={dismiss} />
        <h2 id="resume-title" className="text-xl font-semibold">{t("Resume previous progress?")}</h2>
      </div>
      <p className="break-words font-medium">{progress.title}</p>
      <p className="text-sm text-slate-600">{progress.status === "completed"
        ? t("You completed this version on your last visit.")
        : t("Your last visit ended on scene {number}.", { number: progress.scene_index + 1 })}</p>
      {progress.message_count > 0 && <p className="text-sm text-slate-600">
        {t("Saved classroom messages: {count}", { count: progress.message_count })}
      </p>}
      {error && <p role="alert" className="text-sm text-rose-800">{errorText(error)}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className={primary} disabled={busy} onClick={continueCourse}>{t("Continue previous progress")}</button>
        <button type="button" className={secondary} disabled={busy} onClick={restart}>{t("Start from the beginning")}</button>
      </div>
    </div>
  </dialog>;
}

export default function Classroom() {
  const {prefs}=useProfile();
  const query=useSearchParams();
  const language=query.get("lang");
  const [settings,setSettings]=useState({...prefs,language:language==="en"||language==="zh-CN"?language:prefs.language} as typeof prefs);
  return <Lesson.Provider value={{settings,update:patch=>setSettings(prev=>({...prev,...patch}))}}>
    <LessonPage key={query.toString()}/>
  </Lesson.Provider>;
}

function LessonPage() {
  const router = useRouter();
  const back = useBack();
  const query=useSearchParams();
  const { t, errorText, locale: ui } = useLanguage();
  const {settings,update}=useLesson();
  const locale=settings.language;
  const {prefs,save,user}=useProfile();
  const taskKey="eduagent.generation."+user.id;
  const [submitted,setSubmitted]=useState(()=>localStorage.getItem(taskKey)??"");
  const [generationPhase, setGenerationPhase] = useState<GenerationPhase>();
  const [teacherStyle, setTeacherStyle] = useState<TeacherStyle>("guided");
  const [prepared, setPrepared] = useState<PreparedLecture>();
  const labCursor=useRef<{id:string;step:number;parameter?:number}>({id:"",step:0});
  const saveExercise = useRef<() => Promise<void>>(null);
  const saveNote = useRef<() => Promise<void>>(null);
  const savePlayback = useRef<() => Promise<void>>(null);
  const [session, setSession] = useState<Session>();
  const [resume, setResume] = useState<ResumeInfo>();
  const [tab, setTab] = useState<ClassroomTab>("notes");
  const [railOpen, setRailOpen] = useState(false);
  const railToggle = useRef<HTMLButtonElement>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [boardIndex,selectBoard]=useState(0);
  const boardDialog = useRef<HTMLDialogElement>(null);
  const [boardOpen, setBoardOpen] = useState(false);
  const classroomRef = useRef<HTMLElement>(null);
  const expandButton = useRef<HTMLButtonElement>(null);
  const [centerHost, setCenterHost] = useState<HTMLDivElement | null>(null);
  const [controlsHost, setControlsHost] = useState<HTMLDivElement | null>(null);
  const [teacherHost, setTeacherHost] = useState<HTMLDivElement | null>(null);
  const [noticeHost, setNoticeHost] = useState<HTMLDivElement | null>(null);
  const [composerOpen, setComposerOpen] = useState(false);
  const [voiceActive, setVoiceActive] = useState(false);
  const panelToggle = useRef<HTMLButtonElement>(null);
  const [events, setEvents] = useState<ClassroomEvent[]>([]);
  const [translated, setTranslated] = useState<{ path: string; scene?: Scene; error?: string }>();
  const [question, setQuestion] = useState("");
  const [fraction,setFraction]=useState(0);
  const [paragraph, setParagraph] = useState(0);
  const [reference, setReference] = useState<SlideElement>();
  const modeKey="eduagent.initiative."+user.id;
  const [mode,setMode]=useState(()=>typeof window==="undefined"?"live":localStorage.getItem(modeKey)??"live");
  const live=session?.interactive && mode==="live";
  const reflection = session?.interactive && mode==="invite" ? session.reflection : null;
  const [pending,setPending]=useState<{scene:string;key:string;reason:string}>();
  const [sideSession, setSideSession] = useState(false);
  const [draftVoices, setDraftVoices] = useState<Record<string, { speaker: string; text: string }>>({});
  const [runId, setRunId] = useState("");
  const [steering, setSteering] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const writes=useRef(Promise.resolve());
  const [chainSlide,setChainSlide]=useState<string>();
  function playback(patch:Partial<Pick<typeof prefs,"speed"|"continuous">>){
    update(patch);
    const {speed,continuous}=settings;
    const next={...prefs,speed,continuous,...patch};
    writes.current=writes.current.then(()=>save(next)).catch(e=>setError(e.message));
  }

  async function perform(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await action(); }
    catch (err) { boardDialog.current?.close(); setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }

  function activate(active: Session, history: ClassroomEvent[] = [], resumable = "") {
    if (active.version_id===submitted){localStorage.removeItem(taskKey);setSubmitted("")}
    setSession(active);
    setRailOpen(false);
    setChainSlide(undefined);
    setTeacherStyle(active.teacher_style);
    setPanelOpen(!!resumable || query.get("panel")==="conversation");
    setComposerOpen(false);
    setTab(resumable || query.get("panel")==="conversation" || active.scene?.type!=="slide" ? "conversation" : "notes");
    setEvents(history);
    setQuestion("");
    setReference(undefined);
    const lastScene = history.findLast(event=>event.type==="scene.change")?.seq ?? 0;
    setSideSession(history.findLast(event => event.seq>lastScene && event.type==="classroom.handoff")?.payload.closed === false);
    const language=active.language??active.player_state.language;
    if (language==="en" || language==="zh-CN") update({language});
    setRunId(resumable);
    setResume(undefined);
  }

  async function start(version_id: string) {
    const active: Session = await (await load("/classrooms", { version_id, teacher_style: teacherStyle })).json();
    if (active.scene?.type === "slide") {
      setGenerationPhase("audio");
      const path = "/classrooms/" + active.id + "/lectures/" + active.scene.id;
      const url = path + "?locale=" + (active.language??locale);
      try {
        setPrepared({ url, result: await prepareLecture(load, path, active.language??locale) });
      } catch (err) {
        setPrepared({ url, error: err instanceof Error ? err.message : String(err) });
      } finally {
        setGenerationPhase(undefined);
      }
    }
    activate(active);
  }

  const [jobs, setJobs] = useState<CourseJob[]>([]);
  const [subscription, refreshJobs] = useState(0);
  const activeJob = jobs.find(job => job.id === session?.version_id);
  const waiting = session?.pending && session.scene_index + 1 === session.scene_count;
  useEffect(() => {
    if (session?.pending===false) return;
    const controller = new AbortController();
    const signal = controller.signal;
    void load("/learning-courses/progress", undefined, { signal })
      .then(response => readEvents(response, (_, data) => {
        const snapshot = data as CourseJob[];
        setJobs(snapshot);

      }))
      .catch((err: Error) => { if (!signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [subscription, session?.pending]);
  const roomId = session?.id;
  const flushActivity=useActivity(session?.status==="active"?roomId:undefined);
  const ready = activeJob?.done;
  const generating = session?.pending;
  useEffect(() => {
    if (!generating || !roomId || !ready) return;
    const controller = new AbortController();
    void load("/classrooms/" + roomId, undefined, { signal: controller.signal })
      .then(response => response.json() as Promise<Session>)
      .then(next => setSession(current => current?.id === roomId && current.scene_count <= next.scene_count
        ? { ...current, slides: next.slides, pending: next.pending, scene_count: next.scene_count } : current))
      .catch((err: Error) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [roomId, ready, generating]);
  function manageJob(id: string, action: string) {
    void perform(async () => {
      const response = await requireOk(await request("/learning-courses/tasks/" + id + "/" + action, "POST"));
      const updated: CourseJob = await response.json();
      setJobs(list => list.map(job => job.id === id ? updated : job));
      refreshJobs(value => value + 1);
    });
  }

  async function generateCourse(source: FormData) {
    setBusy(true);setError("");
    source.set("teacher_style", teacherStyle);
    setGenerationPhase("upload");
    try {
      const created: CourseJob = await (await load("/learning-courses/generate", source)).json();
      setSubmitted(created.id);localStorage.setItem(taskKey,created.id);
      requestAnimationFrame(()=>document.querySelector(".submission")?.scrollIntoView({block:"start",behavior:"smooth"}));
      setJobs(list => [created, ...list.filter(job => job.id !== created.id)]);
      refreshJobs(value => value + 1);
      return true;
    } catch(e) {
      setError((e as Error).message);return false;
    } finally {
      setBusy(false);
      setGenerationPhase(undefined);
    }
  }

  const launch=useEffectEvent(async ()=>{
    const existing=query.get("session"), version=query.get("version");
    if(existing) return resumeCourse(existing);
    if(!version)return;
    const chapter=query.get("chapter"), target=query.get("scene");
    if(!chapter&&!target)return openCourse(version);
    const previous=await (await load("/classrooms/courses/"+version+"/resume")).json();
    const room=previous??await (await load("/classrooms",{version_id:version,teacher_style:teacherStyle})).json();
    await load("/classrooms/"+room.id+"/navigation",target?{direction:"scene",scene:target}:{direction:"chapter",chapter:Number(chapter)});
    await resumeCourse(room.id);
  });
  useEffect(()=>{
    if(!query.has("version")&&!query.has("session"))return;
    const frame=requestAnimationFrame(()=>void perform(launch));
    return ()=>cancelAnimationFrame(frame);
  },[query]);
  const advance=useEffectEvent(()=>{
    if(!busy && !waiting && session?.status==="active"){
      void perform(()=>navigate("next",true));
    }
  });
  useEffect(()=>{
    const next=()=>advance();
    window.addEventListener("edu:advance",next);
    return ()=>window.removeEventListener("edu:advance",next);
  },[]);
  async function openCourse(versionId: string) {
    const previous: ResumeInfo | null = await (await load("/classrooms/courses/" + versionId + "/resume")).json();
    if (previous?.untouched) await resumeCourse(previous.id);
    else if (previous) setResume(previous);
    else await start(versionId);
  }

  async function resumeCourse(id: string) {
    const path = "/classrooms/" + id;
    const [active, runsResponse, historyResponse] = await Promise.all([
      load(path).then((response) => response.json() as Promise<Session>),
      load(path + "/runs"),
      load(path + "/events"),
    ]);
    const history: ClassroomEvent[] = [];
    await readEvents(historyResponse, (_name, payload) => history.push(payload as ClassroomEvent));
    const runs: { id: string; resumable: boolean }[] = await runsResponse.json();
    const resumable = runs.find((run) => run.resumable);
    activate(active, history, resumable?.id);
  }

  async function navigate(direction: "previous" | "next" | "scene",continuous=false,target?:string) {
    if (!session) return;
    await saveLesson();
    const response = await load("/classrooms/" + session.id + "/navigation", { direction,scene:target });
    const result: { session: Session; event: ClassroomEvent | null } = await response.json();
    if (result.session.scene?.type !== "slide") closeExpanded();
    selectBoard(0);
    setChainSlide(continuous?result.session.scene?.id:undefined);
    setSession(result.session);
    if (result.event) {
      const event = result.event;
      setEvents((previous) => [...previous, event]);
    }
    if (result.session.scene_index !== session.scene_index) {
      setReference(undefined);
      setSideSession(false);
      setComposerOpen(false);
      if (!panelOpen && result.session.scene?.type === "discussion") setTab("conversation");
    }
  }

  async function consume(response: Response) {
    if (!session) return;
    let ended = false;
    let completed = false;
    setDraftVoices({});
    try {
    await readEvents(response, (name, payload) => {
      if (name === "turn.delta") {
        const delta = payload as { id: string; speaker: string; text: string };
        setDraftVoices((previous) => ({ ...previous, [delta.id]: {
          speaker: delta.speaker, text: (previous[delta.id]?.text ?? "") + delta.text,
        } }));
        return;
      }
      if (name === "turn.started") {
        const start = payload as { run_id?: string };
        if (start.run_id) setRunId(start.run_id);
      } else if (name === "turn.paused") {
        ended = true;
      } else if (name === "turn.failed") {
        showConversation();
        throw new Error((payload as { detail: string }).detail);
      } else if (name === "turn.completed") {
        completed = true;
        const next = payload as Session;
        if (next.scene?.type !== "slide") closeExpanded();
        selectBoard(0);
        setSession(next);
        setRunId("");
        if (next.scene_index !== session.scene_index && next.scene?.type === "discussion") setTab("conversation");
        ended = true;
      } else {
        const item = payload as ClassroomEvent;
        if (name === "agent.action") setDraftVoices({});
        if (name === "whiteboard.action" && item.payload.kind==="clear" && !boardDialog.current?.open) openBoard();
        if (name === "classroom.handoff") setSideSession(!item.payload.closed);
        setEvents((previous) => previous.some(({ seq }) => seq === item.seq) ? previous : [...previous, item]);
      }
    });
    } finally { setDraftVoices({}); }
    if (!ended) throw new Error("Classroom stream paused. Resume the run from the conversation panel.");
    return completed;
  }

  async function turn(data: { attempt_id?:string;kind: "initiative"|"ask"|"debate"|"review"|"explain"|"interactive"|"whiteboard"|"end_discussion";
    text?: string; interaction?: Record<string, unknown>; prefer_board?: boolean }) {
    if (!session) return;
    if (data.kind === "interactive") await saveLesson();
    if(data.kind==="interactive" && live) showConversation();
    return consume(await load("/classrooms/" + session.id + "/messages", {
      ...data, proactive:!!live, interaction:data.interaction??(scene?.id===labCursor.current.id?{step:labCursor.current.step,parameter:labCursor.current.parameter}:undefined), locale, scene_id: scene?.id, reference: reference?.id,
    }));
  }

  function signal(reason:string,revision=0){
    if(!live || !scene || !session || busy || runId)return;
    const key="auto:"+scene.id+":"+reason+":"+revision;
    if(!events.some(e=>e.type==="classroom.initiative" && e.payload.attempt_id===key) && !localStorage.getItem(session.id+key))
      setPending({key,reason,scene:scene.id});
  }
  const intervene=useEffectEvent(()=>{
    if(!pending)return;
    setPending(undefined);
    if(!session || pending.scene!==scene?.id || !live || busy || runId || voiceActive || composerOpen || boardOpen || document.hidden)return;
    setSideSession(true);
    showConversation();
    void perform(async()=>{
      try { await turn({kind:"initiative",attempt_id:pending.key}); }
      catch(error){ setSideSession(false); throw error; }
    });
  });
  useEffect(()=>{
    if(!pending)return;
    const timer=setTimeout(intervene,3200);
    return ()=>clearTimeout(timer);
  },[pending]);
  const shortcuts=useEffectEvent((e:globalThis.KeyboardEvent)=>{
    if(e.key==="Escape" && !e.defaultPrevented && !boardOpen){
      const details=classroomRef.current?.querySelector(".teacher-switch[open],header details[open]");
      if(details){details.removeAttribute("open");e.preventDefault();return}
      if(composerOpen&&!voiceActive){setComposerOpen(false);e.preventDefault();return}
      if(railOpen && !expanded){hideRail();e.preventDefault();return}
      if(panelOpen){hidePanel();e.preventDefault();return}
      if(expanded){closeExpanded();e.preventDefault()}
      return;
    }
    if(!session || busy || voiceActive || runId || boardOpen || e.altKey || e.metaKey || e.ctrlKey || e.defaultPrevented)return;
    if(e.target instanceof HTMLElement && e.target.closest("input,textarea,select,[contenteditable=true],[role=tab],dialog,#scene-rail,.monaco-editor"))return;
    if(e.code==="Space"){
      if(e.target instanceof HTMLElement && e.target.closest("button:not(.lecture-play):focus-visible,a,summary"))return;
      const button=classroomRef.current?.querySelector<HTMLButtonElement>(".lecture-play");
      if(button){e.preventDefault(); if(!e.repeat)button.click()}
    }
    if(e.key==="ArrowLeft"||e.key==="ArrowRight"){
      e.preventDefault();
      if(e.repeat || (e.key==="ArrowLeft"?session.scene_index===0:waiting||session.status==="completed"))return;
      void perform(()=>navigate(e.key==="ArrowRight"?"next":"previous"));
    }
  });
  useEffect(()=>{
    const handle=(e:globalThis.KeyboardEvent)=>shortcuts(e);
    window.addEventListener("keydown",handle);
    return ()=>window.removeEventListener("keydown",handle);
  },[]);
  useEffect(()=>{
    if(!expanded)return;
    const room=classroomRef.current!;
    let timer:ReturnType<typeof setTimeout>;
    function wake(){
      delete room.dataset.idle;
      clearTimeout(timer);
      timer=setTimeout(()=>{
        if(!room.querySelector(".teacher-switch[open],#classroom-stage-composer,dialog[open],#classroom-sidebar:not([hidden])"))room.dataset.idle="true";
      },3000);
    }
    wake();
    const events=["pointermove","pointerdown","keydown","focusin"];
    for(const event of events)room.addEventListener(event,wake);
    return ()=>{
      clearTimeout(timer);delete room.dataset.idle;
      for(const event of events)room.removeEventListener(event,wake);
    };
  },[expanded,panelOpen,composerOpen,boardOpen]);

  function hideRail() {
    setRailOpen(false);
    railToggle.current?.focus();
  }

  function showConversation() {
    setPanelOpen(true);
    setTab("conversation");
  }

  function hidePanel() {
    setPanelOpen(false);
    panelToggle.current?.focus();
  }

  function closeExpanded() {
    setExpanded(false);
    if (document.fullscreenElement === classroomRef.current && document.fullscreenElement) {
      void document.exitFullscreen();
    }
  }

  function toggleExpanded() {
    if (expanded) return closeExpanded();
    setPanelOpen(false);
    setExpanded(true);
    if (document.fullscreenEnabled) void classroomRef.current?.requestFullscreen().catch(() => {});
  }

  useEffect(() => {
    if (!expanded) return;
    const trigger = expandButton.current;
    const frame=requestAnimationFrame(()=>classroomRef.current?.querySelector<HTMLButtonElement>(".slide-play-overlay button")?.focus());
    function onFullscreenChange() {
      if (!document.fullscreenElement) setExpanded(false);
    }
    document.addEventListener("fullscreenchange", onFullscreenChange);
    return () => {
      document.removeEventListener("fullscreenchange", onFullscreenChange);
      cancelAnimationFrame(frame);
      trigger?.focus();
    };
  }, [expanded]);

  function saveLesson() {
    return Promise.all([savePlayback.current?.(),saveNote.current?.(),saveExercise.current?.(),flushActivity()]);
  }

  async function exitLesson() {
    await saveLesson();
    closeExpanded();
    back();
  }

  async function openSideSession(kind: "ask" | "debate", text: string, interaction?: Record<string, unknown>, preferBoard = false) {
    setSideSession(true);
    setComposerOpen(false);
    showConversation();
    if (preferBoard) openBoard();
    if (!await turn({ kind, text, interaction, prefer_board: preferBoard })) {
      boardDialog.current?.close();
      return;
    }
    setQuestion("");
    setReference(undefined);
  }

  function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (question.trim() && !busy && !runId && !voiceActive) {
      const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
      void perform(() => openSideSession("ask", question.trim(), undefined, submitter?.value === "board"));
    }
  }

  const sourceScene = session?.scene;
  const classroomPath = "/classrooms/" + session?.id;
  const path = sourceScene && ["slide", "quiz", "pbl", "discussion"].includes(sourceScene.type)
    ? classroomPath + "/scene?locale=" + locale + "&scene_id=" + sourceScene.id : "";
  const localization = translated?.path === path ? translated : undefined;
  const scene = path ? localization?.scene : sourceScene;
  const [translationRetry, setTranslationRetry] = useState(0);
  const answeredQuestions = sourceScene && session?.progress[sourceScene.id]?.answered;

  useEffect(() => {
    if (!path) return;
    let current = true;
    void load(path).then((response) => response.json()).then((next: Scene) => {
      if (current) setTranslated({ path, scene: next });
    }).catch((err: Error) => {
      if (current) setTranslated({ path, error: err.message });
    });
    return () => { current = false; };
  }, [path, translationRetry, answeredQuestions]);
  const lastSceneChange = events.filter((event) => event.type === "scene.change").at(-1)?.seq ?? 0;
  const sceneEffects = events.filter((event) => event.seq > lastSceneChange);
  // Replay saved effects from older courses. Current turns emit whiteboard.action.
  const effects = sceneEffects.filter(event => event.type === "classroom.effect").map(event => event.payload);
  const labSeek=sceneEffects.findLast(e=>e.payload.actionName==="seek_lab"&&e.payload.scene_id===scene?.id);
  const latestMove=sceneEffects.findLast(e=>e.type==="manager.decision")?.payload.director;
  const focus = effects.findLast(payload => payload.actionName === "spotlight" || payload.actionName === "laser")
    ?.params?.elementId;
  const byTurn = new Map<string,ClassroomEvent[]>();
  const pageForTurn=new Map<string,string>();
  for(const item of events){
    if(item.type==="student.action"&&item.payload.scene_id)pageForTurn.set(item.trace_id,item.payload.scene_id);
    if((item.payload.scene_id??pageForTurn.get(item.trace_id))!==scene?.id)continue;
    if(item.type!=="whiteboard.action"&&!item.payload.actionName?.startsWith("wb_"))continue;
    if(!byTurn.has(item.trace_id))byTurn.set(item.trace_id,[]);
    byTurn.get(item.trace_id)!.push(item);
  }
  const boards=Array.from(byTurn.values()).reverse();
  const drawings = (boards[boardIndex]??[]).flatMap((event): BoardAction[] => {
    if (event.type === "whiteboard.action") return [event.payload as BoardAction];
    if (event.type !== "classroom.effect") return [];
    const { actionName, params } = event.payload;
    if (actionName === "wb_clear") return [{ kind: "clear", text: "", x: 0, y: 0 }];
    if (actionName === "wb_draw_text" && params) {
      const text = params.text || params.content;
      if (text) return [{
        kind: "write", text, x: params.x ?? 40, y: params.y ?? 50,
        width: params.width, height: params.height, fontSize: params.fontSize, color: params.color,
      }];
    }
    if (actionName === "wb_draw_line" && params?.startX != null && params.startY != null &&
      params.endX != null && params.endY != null) {
      return [{ kind: "line", x: params.startX, y: params.startY, endX: params.endX, endY: params.endY,
        color: params.color, width: params.width, style: params.style }];
    }
    return [];
  });
  const board = drawings.slice(drawings.findLastIndex(item=>item.kind==="clear")+1);
  const handoff = events.findLast((event) => event.type === "classroom.handoff" && event.seq > lastSceneChange)?.payload;

  const cue = handoff?.cue;
  const conversationTraces = new Set(events.filter((event) => event.type==="classroom.initiative" || event.type === "student.action" &&
    (event.payload.kind === "ask" || (event.payload.kind==="interactive" && event.payload.proactive) || event.payload.kind === "debate" || event.payload.kind === "end_discussion")).map((event) => event.trace_id));
  const allMessages = events.filter((event) => conversationTraces.has(event.trace_id) &&
    (event.type === "agent.action" || (event.type === "student.action" && event.payload.text)));
  const transitionTrace=events.findLast(e=>e.type==="scene.change")?.trace_id;
  const earlier = allMessages.filter(e=>e.seq<=lastSceneChange && e.trace_id!==transitionTrace);
  const transcript = allMessages.filter(e=>e.seq>lastSceneChange || e.trace_id===transitionTrace);
  const recentHelp = events.findLast((event) => event.type === "agent.action" && event.seq > lastSceneChange &&
    !conversationTraces.has(event.trace_id));
  const latestResult = events.findLast((event) => event.type === "turn.result");
  const result = latestResult && latestResult.seq > lastSceneChange ? latestResult.payload.correct : null;
  const activeSlide = scene?.type === "slide" ? session?.slides.find((item) => item.id === scene.id) : undefined;
  const currentNote = activeSlide && { ...activeSlide, title: scene?.title ?? activeSlide.title };
  const currentNoteId = currentNote?.id;
  useEffect(() => {
    if (panelOpen && tab === "notes" && currentNoteId) {
      document.querySelector('#classroom-panel-notes [aria-current="page"]')
        ?.closest("section")?.scrollIntoView({ block: "nearest" });
    }
  }, [panelOpen, tab, currentNoteId]);

  function tabKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? "notes" : event.key === "End" ? "conversation" :
      tab === "notes" ? "conversation" : "notes";
    setTab(next);
    document.getElementById("classroom-tab-" + next)?.focus();
  }

  async function returnToLecture() {
    if (handoff?.closed === false) {
      let closed = false;
      await perform(async () => { closed = !!await turn({ kind: "end_discussion" }); });
      if (!closed) return false;
    }
    setSideSession(false);
    setComposerOpen(false);
    setReference(undefined);
    setPanelOpen(false);
    return true;
  }

  function questionForm(id: string, focus = false) {
    const discussion = scene?.type === "discussion";
    return <form id={id} className="flex gap-2" onSubmit={ask}>
      <input onFocus={()=>setSideSession(true)} className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" autoFocus={focus}
        aria-label={t(discussion ? "Your question or view" : "Your question")}
        placeholder={t(discussion ? "Share your view or ask a question" : "Ask about this scene")}
        value={question} maxLength={2000} disabled={busy || voiceActive}
        onChange={(event) => setQuestion(event.target.value)} />
      <button className={primary} disabled={busy || !!runId || voiceActive || !question.trim()}>{t("Send")}</button>
      {scene?.type === "slide" && <button className={secondary} type="submit" value="board"
        disabled={busy || !!runId || voiceActive || !question.trim()}>{ui === "zh-CN" ? "提问并画板书" : "Ask with a diagram"}</button>}
    </form>;
  }

  function messageCard(event: ClassroomEvent) {
    const data = event.payload;
    return <article key={event.seq} data-speaker={event.actor.type} data-persona={data.speaker_id} className="rounded-lg bg-slate-100 p-3 text-sm leading-relaxed">
      <h3 className="flex items-center gap-2 font-semibold"><span className="speaker-dot" aria-hidden/>{t(data.persona ?? roles[event.actor.type] ?? event.actor.type)}</h3>
      <p className="mt-1 whitespace-pre-wrap break-words">{data.message ?? data.text}</p>
      {event.type === "agent.action" && <Speak path={classroomPath + "/speech/" + event.seq} load={load} />}
      {data.evidence?.map(item => <Citation key={item.evidence_id} source={item} path={classroomPath} />)}
    </article>;
  }

  function openBoard() {
    selectBoard(0);
    setBoardOpen(true);
    boardDialog.current?.showModal();
  }
  async function demonstrate() {
    openBoard();
    if (!await turn({kind:"whiteboard"})) boardDialog.current?.close();
  }

  const learningHelp = scene && <div className="space-y-3">
    <div className="flex flex-wrap gap-2">
      <button className={secondary} disabled={busy || !!runId} onClick={() => void perform(() => turn({ kind: "explain" }))}>{t("Ask for an explanation")}</button>
      <button className={secondary} disabled={busy || !!runId} onClick={() => void perform(() => turn({ kind: "review" }))}>{t("Review with a classmate")}</button>
      <button className={secondary} disabled={busy || !!runId} onClick={() => void perform(demonstrate)}>{t("Show on whiteboard")}</button>
    </div>
    {recentHelp && messageCard(recentHelp)}
  </div>;
  return (
    <main ref={classroomRef} data-expanded={expanded || undefined} data-classroom={session ? "" : undefined}
      className={session ? "flex h-dvh flex-col overflow-hidden" : "ea-page learn-page"}>
      {pending && pending.scene===scene?.id && <div role="status" data-testid="initiative"
        className="fixed left-1/2 top-20 z-50 flex w-max max-w-[94vw] -translate-x-1/2 items-center gap-5 rounded-2xl bg-teal-950 px-5 py-3 text-sm text-white shadow-xl">
        <span>{ui==="zh-CN"?({lecture:"有同学举手了，想问一个问题",mistake:"助教准备带你换个思路",project:"编程助教想和你复查失败用例"} as Record<string,string>)[pending.reason]:"A classroom agent would like to join"}</span>
        <button className="rounded-lg bg-white/15 px-3 py-1" onClick={()=>{localStorage.setItem(session!.id+pending.key,"skip");setPending(undefined)}}>{ui==="zh-CN"?"跳过":"Skip"}</button>
      </div>}
      {session ? (
        <header className="z-30 flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-slate-200 bg-white px-3 py-2.5 sm:px-6">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <BackButton disabled={busy || voiceActive} label={t("Save and exit lesson")} onBack={() => void perform(exitLesson)} />
            <h1 className="truncate text-base font-semibold sm:text-lg" title={session.title}>{session.title}</h1>
          </div>
          {session.status==="active" && <div className="flex shrink-0 items-center gap-2">
            {session.interactive && <select aria-label={ui==="zh-CN"?"课堂互动":"Participation"} value={mode}
              onChange={e=>{setPending(undefined);setMode(e.target.value);localStorage.setItem(modeKey,e.target.value)}}
              className="rounded-full border border-teal-200 bg-teal-50 px-3 py-2 text-xs font-semibold text-teal-900">
              <option value="live">{ui==="zh-CN"?"沉浸课堂":"Live class"}</option>
              <option value="invite">{ui==="zh-CN"?"先询问我":"Ask first"}</option>
              <option value="quiet">{ui==="zh-CN"?"专注听课":"Quiet"}</option>
            </select>}
            <details className="relative">
              <summary className="grid size-10 cursor-pointer list-none place-items-center rounded-full [&::-webkit-details-marker]:hidden"
                aria-label={t(teacherStyles[session.teacher_style])} title={t(teacherStyles[session.teacher_style])}>
                <TutorFace style={session.teacher_style} />
              </summary>
              <div className="absolute top-full right-0 z-30 mt-2 w-56 rounded-xl border border-slate-200 bg-white p-3 shadow-lg">
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={session.player_state.training_consent === true} disabled={busy}
                    onChange={(event) => {
                      const allowed = event.target.checked;
                      void perform(async () => {
                        await load(classroomPath + "/data-consent", { allowed }, { method: "PATCH" });
                        setSession((current) => current && ({
                          ...current, player_state: { ...current.player_state, training_consent: allowed },
                        }));
                      });
                    }} />
                  {t("Allow reviewed classroom excerpts for model training")}
                </label>
              </div>
            </details>
            <button type="button" id="scene-toggle" ref={railToggle} aria-controls="scene-rail"
              aria-expanded={railOpen} aria-label={ui==="zh-CN"?"教学场景":"Teaching scenes"}
              title={ui==="zh-CN"?"教学场景":"Teaching scenes"} onClick={()=>{
                if (!railOpen && window.matchMedia("(max-width: 63.99rem)").matches) setPanelOpen(false);
                setRailOpen(!railOpen);
              }}>
              <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round">
                <rect x="3" y="4" width="7" height="6" rx="1.3"/><rect x="14" y="4" width="7" height="6" rx="1.3"/>
                <rect x="3" y="14" width="7" height="6" rx="1.3"/><rect x="14" y="14" width="7" height="6" rx="1.3"/>
              </svg>
            </button>
            <button ref={panelToggle} id="classroom-panel-toggle" type="button" className={secondary + " flex h-9 items-center gap-2 !px-2.5"}
              aria-expanded={panelOpen} aria-controls="classroom-sidebar"
              aria-label={t(panelOpen ? "Hide classroom panel" : "Show classroom panel")}
              title={t(panelOpen ? "Hide classroom panel" : "Show classroom panel")}
              onClick={() => {
                if (panelOpen) return hidePanel();
                if (window.matchMedia("(max-width: 63.99rem)").matches) setRailOpen(false);
                setPanelOpen(true);
              }}>
              <span aria-hidden="true" className="relative block h-3.5 w-4 rounded-[3px] border border-current after:absolute after:inset-y-0 after:right-[4px] after:border-r after:border-current" />
              <span className="sr-only">{t("Notes and conversation")}</span>
            </button>
          </div>}
        </header>
      ) : (
        <header className="learn-intro">
          <h1>{t("What would you like to learn?")}</h1>
          <p>{t("Start with a question or a file. Your first chapter opens while the rest is being prepared.")}</p>
        </header>
      )}
      <div className={session ? "flex min-h-0 flex-1 flex-col" : undefined}>
        {error && <div className="my-2 shrink-0"><Feedback state="error" title={errorText(error)} /></div>}
        {session?.status==="completed" ? <div className="min-h-0 flex-1 overflow-auto p-4">
          <LessonSummary path={classroomPath} version={session.version_id} review={id=>void perform(()=>navigate("scene",false,id))}/>
          <div className="mx-auto max-w-3xl"><button className="ea-link" onClick={()=>void perform(()=>navigate("previous"))}>‹ {t("Review lesson")}</button></div>
        </div> : session ? (
          <div className="classroom-shell relative flex min-h-0 flex-1">
            <section className="flex min-h-0 min-w-0 flex-1 flex-col">
              <div className="scene-layout">
                {railOpen && !expanded && <SceneRail key={session.id + ":" + session.scene_count}
                  path={classroomPath} current={sourceScene!.id} close={hideRail}
                  disabled={busy || !!runId || voiceActive || boardOpen}
                  jump={id=>void perform(async()=>{
                    await navigate("scene",false,id);
                    if (window.matchMedia("(max-width: 63.99rem)").matches) hideRail();
                  })}/>}
              <div className="classroom-stage min-h-0 flex-1 overflow-y-auto" key={sourceScene?.id}>
                <div className={"mx-auto space-y-4 px-3 py-4 sm:px-6 sm:py-6" + (scene?.type === "slide" ? "" : " max-w-6xl")}>
                  {scene ? <>
                    {scene.type === "slide" && <div className="classroom-slide relative mx-auto">
                      {expanded && <div className="slide-play-overlay" ref={setCenterHost} />}
                      <Slide key={scene.id + ":" + locale} payload={scene.payload} progress={fraction} focus={reference?.id ?? (sideSession?focus:undefined) ?? scene.payload.elements?.find(item => item.paragraph === paragraph)?.id ?? focus}
                        reference={(item) => { setReference(item); setSideSession(true); showConversation(); }} />
                    </div>}
                    {scene.type==="slide" && activeSlide && !expanded && <div className="lesson-progress">
                      <span>{String(activeSlide.page).padStart(2,"0")} / {String(session.slides.length).padStart(2,"0")}</span>
                      <span className="lesson-progress-track"><i style={{width:100*activeSlide.page/session.slides.length+"%"}}/></span>
                      <button disabled={busy||!!runId} onClick={()=>void perform(demonstrate)}>{ui==="zh-CN"?"分步板书":"Board"}</button>
                      <button disabled={busy||!!runId} onClick={()=>void perform(()=>openSideSession("debate",locale==="zh-CN"?"请两位同学就本页最容易出错的问题举例辩论，再由教师总结。":"Debate a misconception on this page and ask the teacher to summarize."))}>{ui==="zh-CN"?"同学辩论":"Debate"}</button>
                      {session.destinations?.interactive && <button disabled={busy||!!runId} onClick={()=>void perform(()=>navigate("scene",false,session.destinations?.interactive))}>{ui==="zh-CN"?"交互实验":"Lab"} ↗</button>}
                      {session.destinations?.pbl && <button disabled={busy||!!runId} onClick={()=>void perform(()=>navigate("scene",false,session.destinations?.pbl))}>{ui==="zh-CN"?"项目实践":"Project"} ↗</button>}
                    </div>}
                    {scene.type === "interactive" && scene.payload.state_contract?.activity === "rgb" &&
                      <RgbLab key={scene.id} busy={busy || !!runId}
                        initial={session.progress[scene.id]?.interaction as Channels | undefined}
                        submit={(interaction) => void perform(() => turn({ kind: "interactive", interaction }))}
                        ask={(values) => void perform(() => openSideSession("ask", t("Why does this color look this way?") +
                          " RGB (" + [values.red, values.green, values.blue].join(", ") + ")", values))} />}
                    {scene.type === "interactive" && scene.payload.state_contract?.activity === "trace_lab" &&
                      <TraceLab key={scene.id+":"+(labSeek?.seq??0)} initialParameter={labSeek?.payload.params?.parameter??(session.progress[scene.id]?.interaction as {parameter?:number}|undefined)?.parameter}
                        onStep={(step,parameter)=>{labCursor.current={id:scene.id,step,parameter}}} title={scene.title} spec={scene.payload.state_contract as TraceSpec}
                        zh={locale==="zh-CN"} busy={busy||!!runId}
                        initial={labSeek?.payload.params?.step??(session.progress[scene.id]?.interaction as {step?:number}|undefined)?.step}
                        ask={(text,state)=>void perform(()=>openSideSession("ask",text,state))}
                        submit={interaction=>void perform(()=>turn({kind:"interactive",interaction}))}/>}
                    {scene.type === "interactive" && !["trace_lab","rgb"].includes(scene.payload.state_contract?.activity??"") && <Interactive title={scene.title} sceneId={scene.id} html={scene.payload.html ?? ""}
                      state={session.progress[scene.id]?.interaction ?? scene.payload.initial_state ?? {}}
                      submit={(interaction) => { if (!busy && !runId) void perform(() => turn({ kind: "interactive", interaction })); }} />}
                    {scene.type === "discussion" && <p>{scene.payload.topic}</p>}
                    {scene.type === "pbl" && <><p>{scene.payload.goal}</p>
                      {scene.payload.rubric?.runtime === "eduagent-rgb" ?
                        <RgbProject key={scene.id} save={saveExercise} url={classroomPath + "/projects/" + scene.id + "/rgb"} load={load}
                          ask={(text) => void perform(() => openSideSession("ask", text))} /> :
                        scene.payload.rubric?.workspace ?
                          <ProjectWorkspace onFailure={rev=>signal("project",rev)} key={scene.id} save={saveExercise} path={classroomPath + "/projects/" + scene.id + "/workspace"} load={load}
                            ask={(text,coach) => void perform(() => openSideSession("ask", text,coach?{coach}:undefined))} /> :
                        <ProjectPanel key={scene.id + ":" + locale} path={classroomPath} sceneId={scene.id} load={load} ask={(text) => void perform(() => openSideSession("ask", text))} />}
                    </>}
                    {["retest","transfer"].includes(scene.payload.learning_phase??"") && <p className="rounded-lg bg-indigo-50 p-3 text-sm">
                      {t("Try this new question independently before requesting help.")}
                    </p>}
                    {!!scene.payload.questions?.length && <Quiz onMiss={()=>signal("mistake")} key={scene.id} save={saveExercise} questions={scene.payload.questions} go={id=>void perform(()=>navigate("scene",false,id))}
                      path={classroomPath + "/quizzes/" + scene.id} load={load}/>}
                    {scene.type !== "slide" && learningHelp}
                    {scene.type==="interactive" && session.destinations?.pbl &&
                      <button className={primary} disabled={busy||!!runId} onClick={()=>void perform(()=>navigate("scene",false,session.destinations?.pbl))}>{ui==="zh-CN"?"进入项目实践":"Go to project"} →</button>}
                  </> : sourceScene ? localization?.error ? <div className="space-y-2">
                    <p role="alert" className="text-sm text-rose-800">{errorText(localization.error)}</p>
                    <button className={secondary} onClick={() => {
                      setTranslated(undefined);
                      setTranslationRetry((value) => value + 1);
                    }}>{t("Retry")}</button>
                  </div> : <p role="status" className="text-sm text-slate-600">{t("Loading scene in the selected language…")}</p> :
                    null}
                  {result != null && <p role="status" className="text-sm font-medium text-slate-700">
                    {t(result ? "Answer correct" : "Try again")}
                  </p>}
                  <dialog ref={boardDialog} className="room-board" aria-label={t("Classroom whiteboard")} onClose={()=>setBoardOpen(false)}>
                    <button type="button" className="room-icon" aria-label={t("Close")} onClick={()=>boardDialog.current?.close()}>×</button>
                    {!busy && boards.length>1 && <select className="ea-input mb-3 max-w-52" aria-label={t("Board history")} value={boardIndex} onChange={e=>selectBoard(Number(e.target.value))}>
                      {boards.map((turn,i)=><option value={i} key={turn[0].trace_id}>{t("Board history")} · {boards.length-i}</option>)}
                    </select>}
                    {busy ? <p role="status">{t("Waiting for the classroom response…")}</p> :
                      board.length ? boardOpen && boards[boardIndex]?.some(e=>e.payload.step)
                        ? <BoardPlayer key={boards[boardIndex][0].trace_id} actions={board}
                            steps={boards[boardIndex].filter(e=>e.payload.step).map(e=>e.seq)}
                            speech={classroomPath+"/speech/"} load={load}/>
                        : <Whiteboard actions={board}/> : <p>{t("No explanation was generated. Retry from the conversation panel.")}</p>}
                  </dialog>
                </div>
              </div>
              </div>
              {waiting && <div role="status" className="bg-amber-50 py-2 text-center text-sm text-amber-900">
                {activeJob && ["failed", "cancelled"].includes(activeJob.status)
                  ? <button className="ea-button" onClick={() => manageJob(activeJob.id, "resume")}>{t("Continue generating")}</button>
                  : t("More lessons are being prepared. You can leave and return later.")}
              </div>}
              {!expanded && <progress className="scene-meter" aria-label={t("Learning progress")}
                value={sourceScene ? session.scene_index + 1 : session.scene_count} max={session.scene_count} />}
              <div className="room-bottom" data-lecture={activeSlide ? "" : undefined}>
              <nav aria-label={t("Scene navigation")} className="room-bar">
                <button type="button" className="room-icon" disabled={busy || !!runId || voiceActive || session.scene_index === 0}
                  aria-label={t("Previous scene")} title={t("Previous scene")} onClick={() => void perform(() => navigate("previous"))}>
                  <svg aria-hidden="true" viewBox="0 0 24 24"><path d="m15 5-7 7 7 7"/></svg>
                </button>
                {!expanded && activeSlide && <div className="room-seek" ref={setControlsHost} />}
                {session.status === "active" && <button type="button" className="room-icon" disabled={busy || !!runId || voiceActive || waiting}
                  aria-label={t("Next scene")} title={t("Next scene")} onClick={() => void perform(() => navigate("next"))}>
                  <svg aria-hidden="true" viewBox="0 0 24 24"><path d="m9 5 7 7-7 7"/></svg>
                </button>}
                {!expanded && activeSlide && <div className="room-options">
                  <select aria-label={t("Playback speed")} title={t("Playback speed")} value={settings.speed} onChange={e=>playback({speed:Number(e.target.value)})}>
                    {[.5,.75,1,1.25,1.5,1.75,2].map(speed=><option key={speed} value={speed}>{speed}×</option>)}
                  </select>
                  <button type="button" className="room-icon" title={t("Continue to next slide")} aria-label={t("Continue to next slide")}
                    aria-pressed={settings.continuous} onClick={()=>playback({continuous:!settings.continuous})}>
                    <svg aria-hidden="true" viewBox="0 0 24 24"><path d="m3 6 8 6-8 6zM12 6l8 6-8 6z"/></svg>
                  </button>
                </div>}
                {sourceScene?.type === "slide" && <button ref={expandButton} type="button" className="room-icon" onClick={toggleExpanded}
                  aria-pressed={expanded} aria-label={t(expanded ? "Exit presentation" : "Expand slide")} title={t(expanded ? "Exit presentation" : "Expand slide")}>
                  <svg aria-hidden="true" viewBox="0 0 24 24"><path d={expanded ? "M3 9h6V3m6 18v-6h6M3 3l6 6m6 6 6 6":"M3 9V3h6m6 18h6v-6M3 3l6 6m6 6 6 6"}/></svg>
                </button>}
              </nav>
              <div ref={setNoticeHost} className="lecture-transport shrink-0 border-b border-slate-200 bg-white px-3 py-2 empty:hidden sm:px-6" />
              {activeSlide && (expanded ?
                <details className="teacher-switch">
                  <summary title={t(teacherStyles[session.teacher_style])}>
                    <TutorFace style={session.teacher_style} />
                    <span>{t("AI Teacher")}</span>
                    <svg aria-hidden="true" viewBox="0 0 12 12"><path d="M2 8 6 4l4 4Z"/></svg>
                  </summary>
                  <div className="teacher-card" ref={setTeacherHost}/>
                </details> :
                <div className="teacher-row">
                  <TutorFace style={session.teacher_style} />
                  <div className="teacher-card" ref={setTeacherHost}/>
                </div>)}
              {scene && <>
                  <div className="question-tools flex flex-wrap items-center justify-end gap-2" role="group" aria-label={t("Classroom interaction")}>
                    {(activeSlide || board.length > 0) && <button type="button" className="room-icon"
                      aria-label={t("Classroom whiteboard")} title={t(board.length ? "Classroom whiteboard" : "Show on whiteboard")}
                      disabled={busy || !!runId || voiceActive} onClick={board.length ? openBoard : () => void perform(demonstrate)}>
                      <svg aria-hidden="true" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="13" rx="2"/><path d="m8 21 4-5 4 5M7 11l3-3 3 3 4-4"/></svg>
                    </button>}
                    {busy && runId && <button type="button" className={secondary} onClick={async () => {
                      try {
                        await load(classroomPath + "/runs/" + runId + "/control", { action: "cancel" });
                        setRunId("");
                        setComposerOpen(true);
                        showConversation();
                      } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
                    }}>{ui === "zh-CN" ? "打断并提问" : "Interrupt and ask"}</button>}
                    <VoiceInput path={classroomPath} load={load} disabled={busy || !!runId}
                      onActivity={(active) => {
                        setVoiceActive(active);
                        if (active) setComposerOpen(true);
                      }}
                      receive={(text) => { setQuestion(text); setComposerOpen(true); }} />
                    <button type="button" className="room-icon" title={t(composerOpen ? "Close question input" : "Text question")}
                      aria-label={t(composerOpen ? "Close question input" : "Text question")} aria-expanded={composerOpen} aria-controls="classroom-stage-composer"
                      disabled={busy || voiceActive} onClick={() => setComposerOpen((open) => !open)}>
                      <svg aria-hidden="true" viewBox="0 0 24 24">{composerOpen ? <path d="m6 6 12 12M18 6 6 18"/> :
                        <path d="M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2zM7 9h10M7 13h6"/>}</svg>
                    </button>
                  </div>
                {composerOpen && questionForm("classroom-stage-composer", !voiceActive)}
              </>}
              </div>
            </section>
            {panelOpen && <button type="button" tabIndex={-1} aria-label={t("Hide classroom panel")}
              className="absolute inset-0 z-10 bg-slate-950/20 lg:hidden" onClick={hidePanel} />}
            <aside id="classroom-sidebar" aria-label={t("Classroom conversation")} hidden={!panelOpen}
              className={(panelOpen ? "flex " : "hidden ") +
                "absolute inset-y-0 right-0 z-20 w-[min(100%,24rem)] min-h-0 min-w-0 flex-col border-l border-slate-200 bg-white shadow-lg lg:static lg:w-[clamp(19rem,25vw,26rem)] lg:shrink-0 lg:shadow-none"}>
              <div className="flex shrink-0 items-center gap-2 border-b border-slate-200 px-3">
                <div role="tablist" aria-label={t("Classroom conversation")} className="flex flex-1">
                  {(["notes", "conversation"] as const).map((name) => <button key={name} type="button" role="tab"
                    id={"classroom-tab-" + name} aria-selected={tab === name} aria-controls={"classroom-panel-" + name}
                    tabIndex={tab === name ? 0 : -1} onKeyDown={tabKey} onClick={() => setTab(name)}
                    className={"flex-1 border-b-2 px-3 py-2 text-sm font-medium " +
                      (tab === name ? "border-indigo-700 text-indigo-900" : "border-transparent text-slate-600 hover:text-slate-950")}>
                    {t(name === "notes" ? "Notes" : "Conversation")}
                  </button>)}
                </div>
                <button type="button" className="grid size-8 shrink-0 place-items-center rounded-md text-lg text-slate-600 hover:bg-slate-100"
                  aria-label={t("Hide classroom panel")} title={t("Hide classroom panel")} onClick={hidePanel}>
                  <span aria-hidden="true">×</span>
                </button>
              </div>
              <div className="classroom-panels min-h-0 flex-1 p-3">
                <div role="tabpanel" id="classroom-panel-notes" aria-labelledby="classroom-tab-notes" hidden={tab !== "notes"}>
                  <CourseNote key={session.id} save={saveNote} load={load} path={classroomPath+"/note"} />
                  <div className="lecture-scroll">
                  <ClassroomNotes chain={chainSlide===scene?.id} onParagraph={setParagraph} onProgress={setFraction} save={savePlayback} prepared={prepared} teacherStyle={session.teacher_style} classroomPath={classroomPath} slides={session.slides} current={currentNote}
                    initial={currentNote ? session.player_state[currentNote.id + ":" + locale] as PlaybackPosition | undefined : undefined}
                    interrupted={sideSession || composerOpen || voiceActive || boardOpen}
                    canResume={!busy && !runId && !voiceActive && !boardOpen}
                    resume={returnToLecture} reflection={reflection}
                    onCheckpoint={live && session.initiative?.trigger==="lecture"?()=>signal("lecture"):undefined}
                    teacherHost={teacherHost} controlsHost={controlsHost} noticeHost={noticeHost} centerHost={centerHost}
                    onDiscussion={hint=>void perform(()=>openSideSession(hint?"ask":"debate",
                      (hint?t("Assistant, give me a hint."):t("Discuss this slide with two classmates."))+" "+reflection))}
                    load={load}>
                    {learningHelp}
                  </ClassroomNotes>
                  </div>
                </div>
                <div role="tabpanel" id="classroom-panel-conversation" aria-labelledby="classroom-tab-conversation"
                  hidden={tab !== "conversation"} className="space-y-4">
                  {!!earlier.length && <details><summary className="cursor-pointer text-xs text-slate-600">{ui==="zh-CN"?"此前课堂对话":"Earlier messages"} · {earlier.length}</summary><div className="mt-3 space-y-2">{earlier.map(messageCard)}</div></details>}
                  {latestMove && <div className="rounded-xl border border-teal-100 bg-teal-50 p-3 text-sm leading-relaxed text-teal-950">
                    <b className="mr-2">{ui==="zh-CN"?({board:"白板演示",debate:"观点对照",hint:"一步提示",predict:"先做预测",respond:"本轮讲解"} as Record<string,string>)[latestMove.action]:latestMove.action}</b>
                    {latestMove.reason}
                  </div>}
                  <div className="flex flex-col gap-3" aria-live="polite">
                    {!transcript.length && <p className="text-sm text-slate-600">{t(scene?.type === "discussion"
                      ? "Share a view to debate with AI classmates, or start by hearing their arguments."
                      : "Ask a question about the lesson to start the conversation.")}</p>}
                    {transcript.map(messageCard)}
                  </div>
                  {reference && <p className="truncate text-sm text-indigo-900">{t("About this slide element")} · {reference.text}</p>}
                  {cue?.prompt && sideSession && <div className="space-y-2 text-sm">
                    <p>{cue.prompt}</p>
                    <div className="flex flex-wrap gap-2">{cue.options?.map((option) => <button type="button"
                      className={secondary} key={option} disabled={busy || !!runId}
                      onClick={() => void perform(() => openSideSession("ask", option))}>{option}</button>)}</div>
                  </div>}
                  {scene && !composerOpen && questionForm("classroom-sidebar-composer")}
                  {scene?.type === "discussion" && <button className={secondary} disabled={busy || !!runId || voiceActive}
                    onClick={() => void perform(() => openSideSession("debate", question.trim()))}>{t("Debate with AI classmates")}</button>}
                </div>
                {Object.entries(draftVoices).map(([id, voice]) => <div key={id} className="live-voice">
                  <strong>{voice.speaker}</strong><p>{voice.text}</p>
                </div>)}
                {busy && !Object.keys(draftVoices).length && <p role="status" className="text-sm text-slate-600">{t("Waiting for the classroom response…")}</p>}
                {runId && <div className="space-y-2 rounded-lg border border-slate-200 p-3 text-sm">
                  <div className="flex flex-wrap gap-2">
                    {busy ? <button className={secondary} onClick={() => void load(classroomPath + "/runs/" + runId + "/control", { action: "pause" })
                      .catch((err: Error) => setError(err.message))}>{t("Pause run")}</button> :
                      <button className={secondary} onClick={() => void perform(async () => consume(await load(classroomPath + "/runs/" + runId + "/resume", {})))}>{t("Resume run")}</button>}
                    <button className={secondary} onClick={() => void load(classroomPath + "/runs/" + runId + "/control", { action: "cancel" })
                      .then(() => setRunId("")).catch((err: Error) => setError(err.message))}>{t("Cancel run")}</button>
                  </div>
                  <form className="flex gap-2" onSubmit={(event) => {
                    event.preventDefault();
                    void load(classroomPath + "/runs/" + runId + "/control", { action: "steer", instruction: steering })
                      .then(() => setSteering("")).catch((err: Error) => setError(err.message));
                  }}>
                    <input className="min-w-0 flex-1 rounded-md border border-slate-300 px-2" aria-label={t("Run direction")}
                      placeholder={t("Ask for a simpler example")} value={steering} onChange={(event) => setSteering(event.target.value)} />
                    <button className={secondary} disabled={!steering.trim()}>{t("Steer run")}</button>
                  </form>
                </div>}
              </div>
            </aside>
          </div>
        ) : (
          <div className="learn-compose">
            {busy && (query.has("session") || query.has("version")) ?
              <Feedback state="loading" title={t(generationPhase==="audio"?"Preparing audio for the first slide…":"Loading…")}/> :
              <CourseGenerator busy={busy} phase={generationPhase} teacherStyle={teacherStyle} selectTeacher={setTeacherStyle}
                generate={generateCourse}/>}
            {jobs.some(j=>j.id===submitted||j.status!=="completed") && <div className="submission">
              {jobs.some(j=>j.id===submitted && j.status==="completed") &&
                <button className={primary} onClick={()=>router.push("/learn?version="+submitted)}>{t("Enter classroom")}</button>}
                <JobList jobs={jobs} busy={busy} manage={manageJob} enter={id=>router.push("/learn?version="+id)}/>
              <button className="ea-link" onClick={()=>router.push("/courses")}>{t(jobs.some(j=>j.status==="queued"||j.status==="draft"||j.status==="outline"||j.status==="indexing")?"Continue in background":"My courses")} →</button>
            </div>}
          </div>
        )}
      </div>
      {resume && <ResumeDialog progress={resume} busy={busy} error={error}
        continueCourse={() => void perform(() => resumeCourse(resume.id))}
        restart={() => void perform(() => start(resume.version_id))}
        dismiss={back} />}
    </main>
  );
}
