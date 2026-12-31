import { api } from "@/lib/studio-api";
import { useLesson, useProfile } from "../preferences";
import { TutorFace } from "../illustrations";
import { useLanguage } from "@/app/language";
import { useEffect, useRef, useState } from "react";
import { Feedback } from "../../../../../packages/ui/src/components";

export type BoardAction =
  | { kind: "write" | "highlight" | "clear"; label?:string; text: string; x: number; y: number;
    width?: number; height?: number; fontSize?: number; color?: string }
  | { kind: "line"; x: number; y: number; endX: number; endY: number; color?: string; width?: number; style?: string };
type Load = (path: string, data?: unknown) => Promise<Response>;

const button = "ea-button";

export const teacherStyles = {
  guided: "Patient and step-by-step",
  examples: "Energetic and example-driven",
  socratic: "Curious and Socratic",
};
export type TeacherStyle = keyof typeof teacherStyles;

export type GenerationPhase = "upload" | "audio";

const generationStatus: Record<GenerationPhase, string> = {
  upload: "Preparing your source…",
  audio: "Preparing audio for the first slide…",
};

const levels = {
  beginner:"Start with definitions and everyday examples",
  intermediate:"Connect the mechanics to worked examples",
  advanced:"Explore derivations, limits and applications",
};
type Level=keyof typeof levels;

export function CourseGenerator({ busy, phase, teacherStyle, selectTeacher, generate }: {
  busy: boolean; phase?: GenerationPhase; teacherStyle: TeacherStyle;
  selectTeacher: (style: TeacherStyle) => void;
  generate: (source: FormData) => Promise<boolean>;
}) {
  const {t}=useLanguage();
  const {user,prefs}=useProfile();
  const draftKey="eduagent.topic."+user.id;
  const [topic,setTopic]=useState(()=>localStorage.getItem(draftKey)??"");
  const [files,setFiles]=useState<File[]>([]);
  const [template,setTemplate]=useState<File>();
  const [level,selectLevel]=useState<Level>("beginner");
  const [interactive,toggle]=useState(true);
  const [preview,show]=useState("");
  const [hint,setHint]=useState("");
  const dialog=useRef<HTMLDialogElement>(null);
  const audio=useRef<HTMLAudioElement>(null);
  const filePicker=useRef<HTMLInputElement>(null);
  const suggestion=useRef<AbortController|null>(null);
  const sources=files.filter(f=>f!==template);
  const subject=topic.trim()||sources.map(f=>f.name).join(" ");
  function add(list:FileList){
    const next=[...files,...Array.from(list)].filter((file,i,items)=>items.findIndex(f=>f.name===file.name&&f.size===file.size)===i);
    if(next.some(f=>f.size>10*1024*1024)){setHint("The course file must be 10 MB or smaller");return}
    if(next.reduce((sum,f)=>sum+f.size,0)>50*1024*1024){setHint("Keep the combined upload within 50 MB");return}
    setHint("");setFiles(next);
  }
  function confirm(){
    audio.current?.pause();show("");
    selectLevel("beginner");toggle(true);
    dialog.current!.showModal();
    const controller=new AbortController();
    suggestion.current=controller;
    api<{level:Level}>("/learning-courses/level","POST",{topic:subject},{signal:controller.signal})
      .then(result=>{if(!controller.signal.aborted)selectLevel(result.level)})
      .catch(()=>{}); // A recommendation is optional and never blocks manual choice.
  }
  return <form aria-label={t("Generate course")} className="course-generator" onSubmit={async e=>{
    e.preventDefault();
    if(!dialog.current?.open){confirm();return}
    dialog.current.close();
    const data=new FormData();
    data.set("topic",topic.trim());data.set("level",level);data.set("interactive",String(interactive));
    for(const file of sources)data.append("material",file);
    if(template)data.set("template",template);
    if(!await generate(data))return;
    localStorage.removeItem(draftKey);
    setTopic("");setFiles([]);setTemplate(undefined);
  }}>
    <div className="prompt" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!busy)add(e.dataTransfer.files)}}>
      <textarea id="course-topic" aria-label={t("Keywords or topic")} value={topic} maxLength={500} disabled={busy}
        onChange={e=>{setTopic(e.target.value);localStorage.setItem(draftKey,e.target.value)}}
        placeholder={t("For example, color and pixels in digital images")}/>
      {files.map((file,i)=><div className="upload-chip" key={i}>
        <span>{file.name} · {file.size<1024?file.size+" B":file.size<1048576?(file.size/1024).toFixed(1)+" KB":(file.size/1048576).toFixed(2)+" MB"}</span>
        {/\.pptx$/i.test(file.name)?<select aria-label={t("File purpose")+" "+file.name} disabled={busy} value={file===template?"template":"source"}
          onChange={e=>setTemplate(e.target.value==="template"?file:undefined)}>
          <option value="source">{t("Learning material")}</option>
          <option value="template" disabled={!!template&&file!==template}>{t("PPT template")}</option>
        </select>:<small>{t("Learning material")}</small>}
        <button type="button" disabled={busy} aria-label={t("Remove file")+" "+file.name}
          onClick={()=>{setFiles(files.filter(f=>f!==file));if(template===file)setTemplate(undefined);setHint("")}}>×</button>
      </div>)}
      {hint&&<p role="alert">{t(hint)}</p>}
      <div className="prompt-actions">
        <input ref={filePicker} id="course-material" hidden multiple type="file" accept=".pdf,.docx,.pptx,.txt,.md,.markdown,.png,.jpg,.jpeg,.webp"
          onChange={e=>{if(e.target.files)add(e.target.files);e.target.value=""}}/>
        <button type="button" className="ea-button" disabled={busy} onClick={()=>filePicker.current?.click()}>＋ {t("Add files")}</button>
        <small>{t("Learning materials and one optional PPTX template")}</small>
      </div>
    </div>
    <small>{t("PDF, DOCX, PPTX, TXT, Markdown or images, up to 10 MB.")}</small>
    <fieldset disabled={busy} className="tutor-picker">
      <legend>{t("Choose your AI teacher")}</legend>
      <div>
        {Object.entries(teacherStyles).map(([id,title])=><div key={id} className="mentor" data-selected={teacherStyle===id}>
          <button type="button" aria-pressed={teacherStyle===id} onClick={()=>selectTeacher(id as TeacherStyle)}>
            <TutorFace style={id}/><strong>{t(title)}</strong>
          </button>
          <button type="button" className="listen" onClick={async()=>{
            const player=audio.current!;
            if(preview===id){player.pause();show("");return}
            player.src="/voices/"+id+"-"+prefs.language+".wav";
            show(id);await player.play();
          }}>{preview===id?"Ⅱ "+t("Pause"):"▷ "+t("Listen")}</button>
        </div>)}
      </div>
      <audio ref={audio} onEnded={()=>show("")}/>
    </fieldset>
    <button type="button" className="ea-button ea-button--primary generate-button" disabled={busy||!subject}
      onClick={confirm}>{t("Generate course")} <span aria-hidden="true">→</span></button>
    <dialog ref={dialog} className="study-confirm" aria-labelledby="confirm-heading" onClose={()=>suggestion.current?.abort()}>
      <div className="row"><h2 id="confirm-heading">{t("How familiar are you with this topic?")}</h2>
        <button type="button" aria-label={t("Close")} onClick={()=>dialog.current!.close()}>×</button></div>
      <fieldset className="level-options">
        <legend className="sr-only">{t("Learning level")}</legend>
        {Object.entries(levels).map(([key,description])=><label key={key}>
          <input name="level" type="radio" value={key} checked={level===key} onClick={()=>suggestion.current?.abort()} onChange={()=>selectLevel(key as Level)}/>
          <span><strong>{t(key)}</strong><small>{t(description)}</small></span>
        </label>)}
      </fieldset>
      <label className="interaction-switch">
        <span><strong>{t("Interactive lecture")}</strong>
          <small>{t("Get questions and discussion prompts during the lesson. You can always ask questions.")}</small></span>
        <input type="checkbox" role="switch" checked={interactive} onChange={e=>toggle(e.target.checked)}/>
      </label>
      <div className="card-buttons justify-end">
        <button type="button" className="ea-button" onClick={()=>dialog.current!.close()}>{t("Cancel")}</button>
        <button className="ea-button ea-button--primary" disabled={busy}>{t("Start generating")}</button>
      </div>
    </dialog>
    {phase && <Feedback state="loading" title={t(generationStatus[phase])} />}
  </form>;
}

export function Whiteboard({ actions, active }: { actions: BoardAction[]; active?: number }) {
  const { t } = useLanguage();
  return <section className="rounded-lg border border-slate-200 bg-slate-50 p-3">
    <h3 className="text-sm font-semibold">{t("Classroom whiteboard")}</h3>
    {active!==undefined && actions.some(a=>a.kind==="write"&&a.label) &&
      <ol className="mt-3 flex flex-wrap items-center gap-2" aria-label={t("Classroom whiteboard")}>
        {actions.map((a,i)=>a.kind==="write" && a.label && <li key={i} className="inline-flex items-center gap-2">
          {i>0&&<span className="text-teal-700" aria-hidden>⟶</span>}
          <span aria-current={active===i?"step":undefined} className={"rounded-lg border px-3 py-2 text-sm font-semibold "+(active===i?"border-teal-700 bg-teal-800 text-white":"border-slate-200 bg-white")}>{a.label}</span>
        </li>)}
      </ol>}
    <svg viewBox="0 0 960 540" aria-label={t("Classroom whiteboard")} role="img" className="mt-3 w-full rounded-md bg-white text-slate-900">
      {active !== undefined && actions.map((_,i)=><g key={i} transform={"translate(24 "+(19+i*122)+")"}>
        <rect width="912" height="114" rx="16" fill={i===active?"#def7ec":"#f3f8f6"}/>
        <circle cx="37" cy="39" r="21" fill={i===active?"#047857":"#587570"}/>
        <text x="37" y="47" fill="white" textAnchor="middle" fontSize="23">{i+1}</text>
      </g>)}
      {actions.map((item, index) => item.kind === "line"
        ? <line key={index} x1={item.x} y1={item.y} x2={item.endX} y2={item.endY} stroke={item.color ?? "#334155"}
          strokeWidth={item.width ?? 2} strokeDasharray={item.style === "dashed" ? "8 6" : undefined} />
        : item.kind === "highlight"
        ? <g key={index}><circle cx={item.x} cy={item.y} r="26" fill="none" stroke="#4f46e5" strokeWidth="4" />
          {item.text && <text x={item.x + 32} y={item.y + 6} fontSize="24">{item.text}</text>}</g>
        : <foreignObject key={index} x={active === undefined ? item.x : 100} y={item.y}
          width={Math.max(1, Math.min(item.width ?? 940 - item.x, active === undefined ? 960 - item.x : 815))}
          height={Math.max(1, Math.min(item.height ?? 530 - item.y, 540 - item.y))}>
          <p className="m-0 whitespace-pre-wrap break-words leading-tight"
            style={{ fontSize: Math.min(80, Math.max(10, item.fontSize ?? 27)),
              color: /^#[0-9a-f]{6}$/i.test(item.color ?? "") ? item.color : undefined }}>{item.text}</p>
        </foreignObject>)}
    </svg>
  </section>;
}

export function Interactive({ title, sceneId, html, state, submit }: {
  title: string; sceneId: string; html: string; state: Record<string, unknown>; submit: (value: Record<string, unknown>) => void;
}) {
  const iframe = useRef<HTMLIFrameElement>(null);
  const initial = JSON.stringify(state).replaceAll("<", "\\u003c");
  const policy = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:; media-src data:;">';
  const bridge = '<script>window.eduagent={state:' + initial +
    ',report:function(state){parent.postMessage({type:"eduagent:complete",state:state},"*")}};</script>';
  useEffect(() => {
    function onMessage(event: MessageEvent) {
      const frame = iframe.current;
      if (frame && event.source === frame.contentWindow && event.data?.type === "eduagent:complete" &&
          event.data.state && typeof event.data.state === "object" && !Array.isArray(event.data.state)) {
        submit(event.data.state);
      }
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [submit]);
  return <>
    <iframe key={sceneId} ref={iframe} className="min-h-80 w-full rounded-lg border border-slate-200" title={title}
      sandbox="allow-scripts" srcDoc={policy + bridge + html} />
  </>;
}

type Project = {
  tasks: { id: string; title: string; description?: string; milestone?: string }[];
  milestones: { id?: string; title?: string; name?: string }[];
  submissions: Record<string, { revision: number; content: string; assessment: { score: number; feedback: string } }>;
};

export function ProjectPanel({ path, sceneId, load, ask }: { path: string; sceneId: string; load: Load; ask: (text: string) => void }) {
  const { t, errorText } = useLanguage();
  const {settings:{language:locale}}=useLesson();
  const [project, setProject] = useState<Project>();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const url = path + "/projects/" + sceneId;
  useEffect(() => {
    let active = true;
    void load(url + "?locale=" + locale).then((response) => response.json()).then((data: Project) => {
      if (active) setProject(data);
    }).catch((err: Error) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [url, load, locale]);

  async function submit(task: string, content: string) {
    setBusy(true);
    setError("");
    try {
      const data = await (await load(url + "/tasks/" + encodeURIComponent(task), { content, locale })).json();
      setProject((current) => current ? { ...current, submissions: { ...current.submissions, [task]: data } } : current);
    } catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }
  if (error && !project) return <p role="alert" className="text-sm text-rose-800">{errorText(error)}</p>;
  if (!project) return <p className="text-sm text-slate-600">{t("Loading project tasks…")}</p>;
  return <section className="space-y-4">
    {project.tasks.length > 0 && project.tasks.every(task => project.submissions[task.id]?.assessment.score >= 0.8) &&
      <section className="project-summary"><h4>{t("Project report")}</h4>
        {project.tasks.map(task => <p key={task.id}>{task.title} · {Math.round(project.submissions[task.id].assessment.score * 100)}%</p>)}
      </section>}
    {project.milestones.length > 0 && <div>
      <h4 className="font-semibold">{t("Milestones")}</h4>
      <ol className="ml-5 list-decimal text-sm">{project.milestones.map((item, i) => <li key={item.id ?? i}>{item.title ?? item.name ?? t("Milestone {number}", { number: i + 1 })}</li>)}</ol>
    </div>}
    {error && <p role="alert" className="text-sm text-rose-800">{errorText(error)}</p>}
    {project.tasks.map((task) => {
      const saved = project.submissions[task.id];
      const content = drafts[task.id] ?? saved?.content ?? "";
      return <form className="space-y-2 rounded-lg border border-slate-200 p-3" key={task.id}
        onSubmit={(event) => { event.preventDefault(); void submit(task.id, content); }}>
        <h4 className="font-semibold">{task.title}</h4>
        {task.description && <p className="text-sm">{task.description}</p>}
        {task.milestone && <p className="text-xs text-slate-600">{task.milestone}</p>}
        <textarea aria-label={t("Work for {title}", { title: task.title })} className="min-h-24 w-full rounded-md border border-slate-300 p-2 text-sm"
          maxLength={12000} value={content} onChange={(event) => setDrafts({ ...drafts, [task.id]: event.target.value })} />
        <button className={button} disabled={busy || !content.trim()}>{saved ? t("Submit revision") : t("Submit for feedback")}</button>
        <button className={button} type="button" onClick={() => ask([
          locale === "zh-CN" ? "请根据我的当前作品给一个下一步提示。" : "Give me one next step based on my current work.",
          task.title, task.description, content, saved?.assessment.feedback
        ].filter(Boolean).join("\n"))}>{locale === "zh-CN" ? "请项目导师提示" : "Ask the project tutor"}</button>
        {saved && <div className="rounded-md bg-indigo-50 p-3 text-sm">
          <p className="font-semibold">{t("Revision {revision}", { revision: saved.revision })} · {Math.round(saved.assessment.score * 100)}%</p>
          <p className="mt-1 whitespace-pre-wrap">{saved.assessment.feedback}</p>
        </div>}
      </form>;
    })}
  </section>;
}

export function VoiceInput({ path, load, receive, disabled, onActivity }: {
  path: string; load: Load; receive: (text: string) => void;
  disabled?: boolean; onActivity: (active: boolean) => void;
}) {
  const { t, errorText } = useLanguage();
  const recorder = useRef<MediaRecorder>(null);
  const [recording, setRecording] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => () => {
    if (recorder.current?.state === "recording") {
      recorder.current.onstop = null;
      recorder.current.stream.getTracks().forEach((track) => track.stop());
    }
  }, []);
  async function toggle() {
    if (recording) {
      recorder.current?.stop();
      setRecording(false);
      return;
    }
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const instance = new MediaRecorder(stream);
      recorder.current = instance;
      const chunks: Blob[] = [];
      instance.ondataavailable = (event) => chunks.push(event.data);
      instance.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());
        setPending(true);
        try {
          const data = new FormData();
          data.append("recording", new Blob(chunks, { type: instance.mimeType }), "classroom.webm");
          const response = await (await load(path + "/transcription", data)).json();
          receive(response.text);
        } catch (err) { setError(String(err)); }
        finally { setPending(false); onActivity(false); }
      };
      instance.start();
      setRecording(true);
      onActivity(true);
    } catch (err) { setError(String(err)); }
  }
  const label = pending ? t("Transcribing…") : recording ? t("Stop and transcribe") : t("Voice question");
  return <div className="space-y-1">
    <button className="room-icon" title={label} aria-label={label} type="button" disabled={pending || (!recording && disabled)}
      aria-pressed={recording} onClick={() => void toggle()}>
      {pending ? "…" : recording ? "■" : <svg aria-hidden="true" viewBox="0 0 24 24">
        <rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/>
      </svg>}
    </button>
    {error && <p role="alert" className="text-xs text-rose-800">{errorText(error)}</p>}
  </div>;
}

export function Speak({ path, load }: { path: string; load: Load }) {
  const { t, errorText } = useLanguage();
  const [audio, setAudio] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => () => { if (audio) URL.revokeObjectURL(audio); }, [audio]);
  const player = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const label = t(busy ? "Preparing audio…" : playing ? "Pause" : "Listen");
  return <div>
    {audio && <audio ref={player} autoPlay src={audio} onPlaying={()=>setPlaying(true)} onPause={()=>setPlaying(false)} />}
    <button type="button" className="room-icon" title={label} aria-label={label} aria-pressed={playing} disabled={busy}
    onClick={() => {
      if (player.current) {
        if (playing) player.current.pause();
        else void player.current.play().catch(err=>setError(err.message));
        return;
      }
      setBusy(true);
      void load(path).then((response) => response.blob()).then((blob) => setAudio(URL.createObjectURL(blob)))
        .catch((err: Error) => setError(err.message)).finally(() => setBusy(false));
    }}>{busy ? "…" : <svg aria-hidden="true" viewBox="0 0 24 24">
      <path d="M3 9h4l5-4v14l-5-4H3zM16 8q4 4 0 8M19 5q7 7 0 14"/>
    </svg>}</button>
    {error && <p role="alert" className="text-xs text-rose-800">{errorText(error)}</p>}</div>;
}
