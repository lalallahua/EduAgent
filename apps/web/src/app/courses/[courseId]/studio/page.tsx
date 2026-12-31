"use client";

import { useLanguage } from "@/app/language";

import { BackButton } from "@/app/back";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { api, readEvents, request } from "@/lib/studio-api";
import { SlideCanvas, SlideElement, slideElements, type PptTheme } from "./slide-canvas";
import { CourseOperations } from "./operations";
import { PptExports } from "./ppt-exports";
import { PptPreview } from "./ppt-preview";
import type { PptSelection } from "./ppt-preview";
import { CourseMaterials } from "./materials-panel";
import type { Material } from "@/lib/eduagent-api";
import { DesignFields } from "@/app/design";
import { Feedback, PageHeader, PanelHeading, StatusPill } from "@/lib/ui";
import { QuizEditor, validQuiz } from "./quiz-editor";
import type { QuizPayload } from "./quiz-editor";
import type { Locale } from "../../../../../../../packages/shared-types/src/language";

type Outline = {
  chapters: { title: string; objective: string; minutes?: number }[];
  teaching_style?: { introduction: string; examples: string; pacing: string; transitions: string };
};
type Topic = { topic: string; audience: string };
type ScenePayload = QuizPayload & {
  elements?: Partial<SlideElement>[]; narration?: string; evidence_ids?: string[] | null;
  narration_stale?: boolean; canvas_background?: string; import_warnings?: string[];
};
type TemplateLayout = { background: string; slots: Partial<SlideElement>[] };
type Snapshot = { title: string; payload: ScenePayload };
type Scene = Snapshot & { id: string; chapter_id: string; type: string; order_no: number; revision?: number };
type StoredScene = Scene & { revision: number };
type Course = { id: string; title: string; current_version_id: string };
type Document = {
  course_metadata: { title: string; state: string; version_no: number; ppt_mode?: "course" | "paper"; ppt_title?: string | null; ppt_theme?: PptTheme | null };
  curriculum: { chapters: { id: string; title: string }[]; concepts: { id: string; objective?: string; evidence_ids?: string[] }[] };
  scenes: Scene[];
  evidence_manifest: {
    evidence_id: string; material_id?: string; text: string; page_no: number | null;
    source_filename?: string; section?: string; source_url?: string;
  }[];
};
type Proposal = { proposal_id: string; original: Snapshot; corrected: Snapshot; diff: Change[]; content_locale?: Locale | null };
type Change = { path: string; before: unknown; value: unknown };
type Revision = { revision: number; actor_type: string; diff: Change[] };
type FactCheck = { revision: number; issues: { claim: string; suggested_revision: string; evidence_ids: string[] }[] };

const sections = {
  "course-generation": "Course outline",
  "course-materials": "Course materials",
  "course-ppt": "Course PPT",
  "course-stage": "Scenes",
  "course-operations": "Course operations",
};

function currentSection() {
  const id = location.hash.slice(1);
  return Object.hasOwn(sections, id) ? id : "course-generation";
}

const primary = "ea-button ea-button--primary";
const secondary = "ea-button";
const field = "ea-input w-full";

function snapshot(scene: StoredScene): Snapshot {
  return { title: scene.title, payload: scene.payload };
}

function savedOutline(document: Document): Outline | undefined {
  const { chapters, concepts } = document.curriculum;
  if (!chapters.length || chapters.length > 5 || !concepts.length) return;
  return { chapters: chapters.map(({ id, title }) => ({
    title, objective: concepts.find(concept => concept.id === id)?.objective ?? "",
  })) };
}

function Diff({ changes, quiz }: { changes: Change[]; quiz: boolean }) {
  const { t } = useLanguage();
  return changes.map(({ path, before, value }) => (
    <details key={path} className="rounded-lg border border-slate-200 p-3">
      <summary className="cursor-pointer text-sm font-medium">{path === "/title" ? t("Title") : t("Scene content")}</summary>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        {[[before, "Before"], [value, "After"]].map(([result, heading], index) => <div key={index}>
          <p className="mb-2 text-xs font-semibold">{t(String(heading))}</p>
          {quiz && path === "/payload" ? <QuizEditor payload={result as QuizPayload} /> :
            <p className="whitespace-pre-wrap break-words rounded bg-slate-50 p-2 text-sm">
              {typeof result === "string" ? result : JSON.stringify(result, null, 2)}
            </p>}
        </div>)}
      </div>
    </details>
  ));
}

export default function Studio() {
  const { t, label, errorText, locale } = useLanguage();
  const { courseId } = useParams<{ courseId: string }>();
  const [version, setVersion] = useState("");
  const [doc, setDoc] = useState<Document>();
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [topic, setTopic] = useState<Topic>({ topic: "", audience: "" });
  const [useWeb, setUseWeb] = useState(false);
  const [duration, setDuration] = useState("");
  const [teacherReference, setTeacherReference] = useState("");
  const [design,style]=useState("fresh");
  const [depth,level]=useState("standard");
  const [pptTheme, setPptTheme] = useState<PptTheme | null>(null);
  const [pptLayouts, setPptLayouts] = useState<TemplateLayout[]>([]);
  const [importFile, setImportFile] = useState<File>();
  const importInput = useRef<HTMLInputElement>(null);
  const importRequest = useRef("");
  const [importChapter, setImportChapter] = useState("");
  const [paperMode, setPaperMode] = useState(false);
  const [materials, setMaterials] = useState<Material[]>([]);
  const [selectedMaterials, setSelectedMaterials] = useState<string[]>([]);
  const [section, setSection] = useState("course-generation");
  const [previewedPpt, setPreviewedPpt] = useState<PptSelection & { versionId: string }>();
  const [outline, setOutline] = useState<Outline>();
  const [outlineTrace, setOutlineTrace] = useState("");
  const [pptQueueError, setPptQueueError] = useState("");
  const [storedScene, setStoredScene] = useState<StoredScene>();
  const [variants, setVariants] = useState<Partial<Record<Locale, StoredScene>>>({});
  const [drafts, setDrafts] = useState<Partial<Record<Locale | "original", Snapshot>>>({});
  const [translationError, setTranslationError] = useState<{ key: string; detail: string }>();
  const [translationRetry, setTranslationRetry] = useState(0);
  const [payloadText, setPayloadText] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [history, setHistory] = useState<Revision[]>([]);
  const [factCheck, setFactCheck] = useState<FactCheck>();
  const [instruction, setInstruction] = useState("");
  const [pendingProposal, setProposal] = useState<Proposal>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [command,setCommand]=useState("");
  const [status, setStatus] = useState("");
  const [sceneKind, setSceneKind] = useState<"interactive" | "pbl">("interactive");
  const [sceneTitle, setSceneTitle] = useState("");
  const [chapterId, setChapterId] = useState("");

  const documentPath = "/courses/" + courseId + "/versions/";
  const generationPath = "/courses/" + courseId + "/generation/";
  const activePpt = previewedPpt?.versionId === version ? previewedPpt : undefined;
  const localized = storedScene?.type === "slide" || storedScene?.type === "quiz";
  const draftKey = localized ? locale : "original";
  const variant = variants[locale];
  const scene = localized ? (
    variant?.id === storedScene?.id && variant?.revision === storedScene?.revision ? variant : undefined
  ) : storedScene;
  const editing = scene ? (drafts[draftKey] ?? snapshot(scene)) : undefined;
  const proposal = pendingProposal?.content_locale === (localized ? locale : null) ? pendingProposal : undefined;
  const otherLanguageEdits = Object.entries(drafts).some(([key, value]) => key !== draftKey && value !== undefined)
    || Boolean(pendingProposal && !proposal);
  const editable = doc?.course_metadata.state === "draft" && !proposal && !otherLanguageEdits;
  const localizationPath = localized && storedScene
    ? "/scenes/" + storedScene.id + "/localized?locale=" + locale + "&revision=" + storedScene.revision : "";
  const loadingLocalized = !!localizationPath && !scene;

  useEffect(() => {
    if (!loadingLocalized) return;
    let current = true;
    void api<StoredScene>(localizationPath).then((data) => {
      if (current) setVariants((previous) => ({ ...previous, [locale]: data }));
    }).catch((err: Error) => {
      if (current) setTranslationError({ key: localizationPath, detail: err.message });
    });
    return () => { current = false; };
  }, [loadingLocalized, localizationPath, locale, translationRetry]);
  const changes: Change[] = scene && editing ? [
    { path: "/title", before: scene.title, value: editing.title },
    { path: "/payload", before: scene.payload, value: editing.payload },
  ].filter((change) => JSON.stringify(change.before) !== JSON.stringify(change.value)) : [];
  const jsonEditor = scene?.type !== "slide" && scene?.type !== "quiz";
  const quizIsValid = scene?.type !== "quiz" || !editing || validQuiz(editing.payload);
  const dirty = otherLanguageEdits || changes.length > 0 ||
    (jsonEditor && editing && payloadText !== JSON.stringify(editing.payload, null, 2));
  const elements = slideElements(editing?.payload.elements ?? []);
  const active = elements.find((element) => element.id === selected[0]);

  useEffect(() => {
    let current = true;
    async function load() {
      const course = (await api<Course[]>("/courses")).find((item) => item.id === courseId);
      if (!course) throw new Error("Course not found");
      const document = await api<Document>(documentPath + course.current_version_id + "/document");
      if (current) {
        setSection(currentSection());
        setVersion(course.current_version_id);
        setDoc(document);
        setTopic({ topic: document.course_metadata.ppt_title || course.title, audience: "" });
        setPptTheme(document.course_metadata.ppt_theme ?? null);
        setPaperMode(document.course_metadata.ppt_mode === "paper");
        setOutline(savedOutline(document));
        setOutlineTrace("");
        setSelectedMaterials([...new Set(document.evidence_manifest.flatMap(item => item.material_id ? [item.material_id] : []))]);
      }
    }
    void load().catch((err: Error) => { if (current) setError(err.message); });
    return () => { current = false; };
  }, [courseId, documentPath, loadAttempt]);

  useEffect(() => {
    function syncSection() {
      setSection(currentSection());
      window.scrollTo(0, 0);
    }
    window.addEventListener("hashchange", syncSection);
    return () => window.removeEventListener("hashchange", syncSection);
  }, []);

  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setStatus("");
    try { await action(); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }

  async function loadDocument(id: string) {
    setDoc(await api<Document>(documentPath + id + "/document"));
    if (id !== version) setImportChapter("");
    setVersion(id);
    setPptQueueError("");
  }

  async function author(undo:boolean){
    if(!scene)return;
    const next=await api<{version_id:string;scene_id?:string}>(documentPath+version+"/author","POST",{
      scene_id:scene.id,base_revision:scene.revision,instruction:command,locale,undo
    });
    setCommand("");setStoredScene(undefined);setChapterId("");
    await loadDocument(next.version_id);
    if(next.scene_id) await openScene(next.scene_id);
    setStatus(locale==="zh-CN"?(undo?"已切回上一版草稿":"已生成新草稿，请检查后再发布"):(undo?"Previous draft restored":"New draft ready for review"));
  }

  function setEditing(value: Snapshot) {
    const edited = scene && JSON.stringify(snapshot(scene)) !== JSON.stringify(value);
    setDrafts((previous) => ({ ...previous, [draftKey]: edited ? value : undefined }));
  }

  function resetEditor(value: Snapshot) {
    setDrafts({});
    setPayloadText(JSON.stringify(value.payload, null, 2));
    setProposal(undefined);
    setSelected([]);
  }

  async function openScene(id: string) {
    const [data, revisions] = await Promise.all([api<StoredScene>("/scenes/" + id), api<Revision[]>("/scenes/" + id + "/revisions")]);
    setStoredScene(data);
    setVariants({});
    setTranslationError(undefined);
    setHistory(revisions);
    setFactCheck(undefined);
    resetEditor(snapshot(data));
  }

  function selectMaterial(id: string, checked: boolean) {
    setSelectedMaterials(ids => checked ? [...ids, id] : ids.filter(value => value !== id));
    if (paperMode) {
      setOutline(undefined);
      setOutlineTrace("");
    }
  }

  function moveOutlineChapter(index: number, direction: -1 | 1) {
    if (!outline) return;
    const chapters = outline.chapters.slice();
    const next = index + direction;
    [chapters[index], chapters[next]] = [chapters[next], chapters[index]];
    setOutline({ ...outline, chapters });
  }

  function changePptType(paper: boolean) {
    setPaperMode(paper);
    setOutline(undefined);
    setOutlineTrace("");
  }

  const paperSourcesReady = selectedMaterials.length > 0 &&
    selectedMaterials.every(id => materials.some(material => material.id === id && material.status === "ready"));

  async function generate(phase: "outline" | "draft") {
    setStatus(phase === "outline" ? "Generating outline…" : "Creating PPT slides and speaker notes…");
    const input = {
      ...topic, locale, material_ids: selectedMaterials, use_materials: selectedMaterials.length > 0,
      design,depth,ppt_mode: paperMode ? "paper" : "course", use_web: useWeb, ppt_theme: pptTheme, ppt_layouts: pptLayouts,
      duration_minutes: duration ? Number(duration) : null, teacher_reference: teacherReference.trim(),
    };
    const response = await request(generationPath + phase, "POST", phase === "outline"
      ? input : { request: input, outline, outline_trace_id: outlineTrace });
    let result: { trace_id: string; outline?: Outline; version_id?: string; detail?: string; ppt_export_id?: string; ppt_export_error?: string } | undefined;
    await readEvents(response, (name, data) => {
      if (name === "generation.progress") {
        const { node, attempt } = data as { node: string; attempt: number };
        const labels: Record<string, string> = {
          retrieve: "Source retrieval complete",
          generate: attempt > 1 ? "Regenerated content" : "Model output received",
          validate: phase === "draft" ? "Checking slide content" : "Checking the outline",
          narrate: "Speaker notes ready",
        };
        if (labels[node]) setStatus(labels[node]);
      }
      if (name === "generation.failed" || name === "generation.completed") result = data as typeof result;
    });
    if (!result || result.detail) {
      setStatus("");
      throw new Error(result?.detail ?? "Generation was interrupted");
    }
    if (result.outline) {
      setOutline(result.outline);
      setOutlineTrace(result.trace_id);
      setStatus("Outline ready for review");
      location.hash = "course-ppt";
    }
    if (result.version_id) {
      await loadDocument(result.version_id);
      setStoredScene(undefined);
      setDrafts({});
      setVariants({});
      setChapterId("");
      setPptQueueError(result.ppt_export_error ?? "");
      setStatus(result.ppt_export_id ? "Slides and speaker notes are ready" : "");
    }
  }

  async function uploadPpt<T>(path: string, file: File, fields: Record<string, string> = {}) {
    const data = new FormData();
    data.set("file", file);
    for (const [name, value] of Object.entries(fields)) data.set(name, value);
    const response = await fetch("/api/eduagent" + path, { method: "POST", body: data });
    const body = await response.json();
    if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : response.statusText);
    return body as T;
  }

  async function importPpt() {
    if (!importFile) return;
    const fields = { request_id: importRequest.current, locale, ...(importChapter ? { chapter_id: importChapter } : {}) };
    const result = await uploadPpt<{ scene_ids: string[]; warnings: unknown[] }>(
      documentPath + version + "/ppt-import", importFile, fields,
    );
    await loadDocument(version);
    if (result.scene_ids[0]) {
      await openScene(result.scene_ids[0]);
      location.hash = "course-stage";
    }
    setImportFile(undefined);
    if (importInput.current) importInput.current.value = "";
    setStatus(locale === "zh-CN"
      ? "已导入 " + result.scene_ids.length + " 页。请逐页检查版式，再补充讲稿。"
      : "Imported " + result.scene_ids.length + " slides. Review the layout before writing speaker notes.");
  }

  async function generateOutstandingNotes() {
    if (!doc) return;
    const outstanding = doc.scenes.filter(item => item.type === "slide"
      && (!item.payload.narration?.trim() || item.payload.narration_stale));
    try {
      for (const [index, item] of outstanding.entries()) {
        setStatus(locale === "zh-CN" ? "生成讲稿 " + (index + 1) + "/" + outstanding.length
          : "Generating notes " + (index + 1) + "/" + outstanding.length);
        const current = await api<StoredScene>("/scenes/" + item.id);
        if (current.payload.narration?.trim() && !current.payload.narration_stale) continue;
        await api("/scenes/" + item.id + "/narration", "POST", { base_revision: current.revision, locale });
      }
      setStatus("Speaker notes ready");
    } finally {
      await loadDocument(version);
      if (scene) await openScene(scene.id);
    }
  }

  async function addLearningScene() {
    if (!doc) return;
    const chapter = chapterId || doc.curriculum.chapters[0]?.id || (await api<{ id: string }>(
      documentPath + version + "/chapters", "POST", { title: t("Practice"), order_no: 1 },
    )).id;
    const current = doc.scenes.filter((item) => item.chapter_id === chapter);
    const highest = Math.max(0, ...current.map((item) => item.order_no));
    const payload = sceneKind === "interactive" ? {
      html: '<main style="padding:1rem;font:16px system-ui"><h2>' + t("Interactive practice") +
        "</h2><p>" + t("Submit the finished activity to the classroom.") +
        '</p><button onclick="eduagent.report({completed:true})">' + t("Complete activity") + "</button></main>",
      initial_state: { completed: false }, state_contract: { goal: { completed: true } },
    } : {
      goal: t("Apply the course concepts to a real example."),
      milestones: [{ id: "draft", title: t("Draft and explain the solution") }],
      tasks: [{ id: "solution", title: t("Submit your solution"), description: t("Explain your method and include a concrete example."), milestone: "draft" }],
      rubric: { accuracy: t("Uses the relevant concept correctly"), reasoning: t("Explains each step clearly") },
    };
    const created = await api<{ id: string }>("/chapters/" + chapter + "/scenes", "POST", {
      title: sceneTitle, order_no: highest + 1, type: sceneKind, payload,
    });
    await Promise.all([loadDocument(version), openScene(created.id)]);
    setSceneTitle("");
    setStatus("Scene added");
  }

  function editElements(next: SlideElement[]) {
    if (!editing) return;
    setEditing({ ...editing, payload: { ...editing.payload, elements: next } });
  }

  async function save() {
    if (!scene || !editing) return;
    const path = "/scenes/" + scene.id;
    if (proposal) await api(path + "/revisions/" + proposal.proposal_id + "/approve", "POST");
    else await api(path, "PATCH", {
      title: editing.title, payload: jsonEditor ? JSON.parse(payloadText) : editing.payload,
      base_revision: scene.revision, ...(localized ? { content_locale: locale } : {}),
    });
    await Promise.all([openScene(scene.id), loadDocument(version)]);
    setStatus("Revision saved");
  }

  const breadcrumb = <nav className="workspace-breadcrumb" aria-label={t("Course navigation")}>
    <BackButton /><span aria-current="page">{t("Course studio")}</span>
  </nav>;

  if (!doc) return <main data-editor className="ea-page">
    {breadcrumb}
    <PageHeader title={t("Course studio")} />
    {error ? <Feedback state="error" title={t("Could not load course workspace")} detail={errorText(error)}
      action={<button className={secondary} onClick={() => { setError(""); setLoadAttempt(loadAttempt + 1); }}>{t("Retry")}</button>} /> :
      <Feedback state="loading" title={t("Loading course workspace…")} />}
  </main>;

  const evidenceIds = scene?.payload.evidence_ids ??
    doc.curriculum.concepts.find(concept => concept.id === scene?.chapter_id)?.evidence_ids ?? [];
  const slideSources = [...new Set(evidenceIds.flatMap(id => {
    const item = doc.evidence_manifest.find(source => source.evidence_id === id);
    if (!item) return [];
    const name = item.source_filename || item.section || t("Course source");
    if (item.page_no != null) return [name + " · " + (locale === "zh-CN" ? "第 " + item.page_no + " 页" : "p. " + item.page_no)];
    return [item.source_filename && item.section ? name + " · " + item.section : name];
  }))];

  return (
    <main data-editor className="ea-page">
      <div className="workspace-header">
        {breadcrumb}
        <PageHeader title={doc.course_metadata.title}
          description={t("Version {version}", { version: doc.course_metadata.version_no })}
          actions={<>
            <StatusPill state={doc.course_metadata.state}>{label(doc.course_metadata.state)}</StatusPill>
            {doc.course_metadata.state === "draft" && <button className={primary} disabled={busy || dirty || !!pendingProposal || !doc.scenes.length}
              onClick={() => void perform(async () => {
                await api(documentPath + version + "/publish", "POST");
                await loadDocument(version);
                setStatus("Available in your learning library");
              })}>{t("Publish version")}</button>}
            {doc.course_metadata.state === "published" && <button className={secondary} disabled={busy}
              onClick={() => void perform(async () => {
                const next = await api<{ version_id: string }>(documentPath + version + "/draft-copy", "POST");
                await loadDocument(next.version_id);
                setStoredScene(undefined);
                setDrafts({});
                setVariants({});
                setChapterId("");
                setStatus("Draft copied for revision");
              })}>{t("Copy to new draft")}</button>}
          </>} />
      </div>
      <nav className="workspace-jump" aria-label={t("Workspace sections")}>
        {Object.entries(sections).map(([id, title], index) =>
          <a key={id} href={"#" + id} aria-current={section === id ? "page" : undefined}>
            <span aria-hidden="true">{index + 1}</span>{t(title)}
          </a>)}
      </nav>

      <div className="workspace-content grid min-w-0 gap-5">
        {error && <Feedback state="error" title={errorText(error)} />}
        {busy ? <Feedback state="loading" title={t(status || "Working…")} /> :
          status && <Feedback state="success" title={t(status)} />}
        <section hidden={section !== "course-generation"} id="course-generation" className="ea-panel ea-panel-body space-y-4">
          <PanelHeading title={t("Course outline")} actions={doc.course_metadata.state === "draft" &&
            <a href="#course-ppt" className="ea-button ea-button--small">{t("Import slides")}</a>
          } />
          <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void perform(() => generate("outline")); }}>
            <div className="grid gap-3 sm:grid-cols-[2fr_1fr]">
              <label className="grid gap-1 text-sm">{t(paperMode ? "Paper title or focus" : "Topic")}<input className={field} required maxLength={500} value={topic.topic} disabled={busy}
                onChange={(event) => { setTopic({ ...topic, topic: event.target.value }); setOutline(undefined); }} /></label>
              <label className="grid gap-1 text-sm">{t("Learners")}<input className={field} maxLength={300} value={topic.audience} disabled={busy}
                onChange={(event) => { setTopic({ ...topic, audience: event.target.value }); setOutline(undefined); }} placeholder={t("First-year students")} /></label>
            </div>
            <details className="rounded-lg border border-slate-200 p-3">
              <summary className="cursor-pointer text-sm font-medium">{locale === "zh-CN" ? "课时与讲授风格" : "Duration and teaching style"}</summary>
              <div className="mt-3 grid gap-3">
                <label className="ea-field">{locale === "zh-CN" ? "单次长课时长（分钟，25–240）" : "Long session length (25–240 minutes)"}
                  <input className={field} type="number" min={25} max={240} value={duration} disabled={busy}
                    onChange={event => { setDuration(event.target.value); setOutline(undefined); setOutlineTrace(""); }} />
                </label>
                <label className="ea-field">{locale === "zh-CN" ? "参考讲课文本" : "Teaching transcript sample"}
                  <textarea className={field} rows={4} maxLength={7000} value={teacherReference} disabled={busy}
                    onChange={event => { setTeacherReference(event.target.value); setOutline(undefined); setOutlineTrace(""); }} />
                </label>
              </div>
            </details>
            <fieldset className="space-y-2 rounded-lg border border-slate-200 p-3" disabled={busy}>
              <legend className="px-1 text-sm font-medium">{t("Choose materials for the slides")}</legend>
              {materials.length ? <div className="grid gap-2 sm:grid-cols-2">
                {materials.map(material => <label key={material.id} className="flex min-w-0 items-center gap-2 rounded-lg bg-slate-50 p-2 text-sm">
                  <input type="checkbox" disabled={material.status !== "ready" && !selectedMaterials.includes(material.id)} checked={selectedMaterials.includes(material.id)}
                    onChange={event => selectMaterial(material.id, event.target.checked)} />
                  <span className="min-w-0 break-words">{material.original_filename}</span>
                  {material.status !== "ready" && <span className="ml-auto shrink-0 text-xs text-slate-500">{label(material.status)}</span>}
                </label>)}
              </div> : <a href="#course-materials" className="ea-link text-sm">{t("Upload and process files in Course materials.")}</a>}
              <p className="text-xs text-slate-600">{t(paperMode
                ? "Select at least one processed paper material."
                : "Only processed files can be selected. With no selection, generation uses the topic.")}</p>
            </fieldset>
            <div className="preference-grid"><DesignFields {...{design,depth,style,level}}/></div>
            {!paperMode && !selectedMaterials.length && <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={useWeb} onChange={event => { setUseWeb(event.target.checked); setOutline(undefined); }} disabled={busy} />
              {t("Use web sources")}
            </label>}
            <button className={primary} disabled={busy || dirty || !!pendingProposal || !topic.topic.trim() || (paperMode && !paperSourcesReady)}>
              {t(paperMode ? "Generate paper outline" : "Generate outline")}
            </button>
          </form>
        </section>

        <div className="studio-group" hidden={section !== "course-ppt"}>
        <PptExports key={version} courseId={courseId} versionId={version} selection={activePpt}
          paperMode={paperMode} modeDisabled={busy} onPaperModeChange={changePptType}
          queueError={pptQueueError} onExportQueued={() => setPptQueueError("")}
          onGenerate={() => void perform(() => generate("draft"))}
          canGenerate={!!outline && !busy && !dirty && !pendingProposal && !!topic.topic.trim() && (!paperMode || paperSourcesReady) &&
            outline.chapters.every(chapter => chapter.title.trim() && chapter.objective.trim())}
          outlineEditor={outline && <>
            <div className="flex flex-wrap items-end gap-2">
              <label className="ea-field min-w-0 flex-1">{locale === "zh-CN" ? "复用 PPTX 页面版式" : "Reuse PPTX page layouts"}
                <input className="ea-input" type="file" accept=".pptx" disabled={busy} onChange={event => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (!file) return;
                  void perform(async () => {
                    const [layout, theme] = await Promise.allSettled([
                      uploadPpt<{ layouts: TemplateLayout[] }>("/generation/ppt-layouts", file),
                      uploadPpt<PptTheme>("/generation/ppt-theme", file),
                    ]);
                    if (layout.status === "rejected" && theme.status === "rejected") throw layout.reason;
                    setPptLayouts(layout.status === "fulfilled" ? layout.value.layouts : []);
                    setPptTheme(theme.status === "fulfilled" ? theme.value : null);
                    setStatus(layout.status === "fulfilled"
                      ? (locale === "zh-CN" ? "已读取可复用的页面版式。" : "Page layouts are ready.")
                      : (locale === "zh-CN" ? "该文件只有配色和字体可用。" : "Only colors and fonts are available for this file."));
                  });
                }} />
              </label>
              {(pptTheme || pptLayouts.length > 0) && <button className={secondary} type="button" disabled={busy}
                onClick={() => { setPptTheme(null); setPptLayouts([]); }}>{t("Use default theme")}</button>}
            </div>
            {pptTheme && <div className="flex gap-1.5" aria-label={t("PPT colors")}>
              {Object.entries(pptTheme).filter(([key]) => key !== "font").map(([key, color]) => <span key={key} title={color ?? undefined}
                className="size-5 rounded border border-slate-300" style={{ backgroundColor: color ?? undefined }} />)}
            </div>}
            {pptTheme?.font && <p className="text-sm text-slate-600">{pptTheme.font}</p>}
            <h3 className="font-semibold">{t("Review outline")}</h3>
            {outline.teaching_style && <p className="rounded-lg bg-slate-50 p-3 text-sm">
              {Object.values(outline.teaching_style).join(" · ")}</p>}
            {outline.chapters.map((chapter, index) => <div className="grid gap-2 rounded-lg border border-slate-200 p-3 md:grid-cols-2" key={index}>
              {(["title", "objective"] as const).map(key => <label className="grid gap-1 text-sm" key={key}>
                {t(key === "title" ? "Title" : "Objective")}<input className={field} required maxLength={key === "title" ? 180 : 500}
                  value={chapter[key]} disabled={busy}
                  onChange={event => setOutline({ ...outline, chapters: outline.chapters.map((row, i) => i === index ? { ...row, [key]: event.target.value } : row) })} />
              </label>)}
              <div className="flex flex-wrap gap-2 md:col-span-2">
                <button type="button" className={secondary} disabled={busy || index === 0}
                  onClick={() => moveOutlineChapter(index, -1)}>{t("Move chapter up")}</button>
                <button type="button" className={secondary} disabled={busy || index === outline.chapters.length - 1}
                  onClick={() => moveOutlineChapter(index, 1)}>{t("Move chapter down")}</button>
                {chapter.minutes && <span className="self-center text-sm tabular-nums text-slate-600">{chapter.minutes} min</span>}
                <button type="button" className={secondary} disabled={busy || !!duration || outline.chapters.length === 1}
                  onClick={() => setOutline({ ...outline, chapters: outline.chapters.filter((_, i) => i !== index) })}>{t("Remove chapter")}</button>
              </div>
            </div>)}
            <button type="button" className={secondary} disabled={busy || !!duration || outline.chapters.length >= 5}
              onClick={() => setOutline({ ...outline, chapters: [...outline.chapters, { title: "", objective: "" }] })}>{t("Add chapter")}</button>
          </>}
          onPreview={selection => {
            setPreviewedPpt({ ...selection, versionId: version });
            location.hash = "course-stage";
          }} />
        {doc.course_metadata.state === "draft" && <section className="ea-panel ea-panel-body space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">{locale === "zh-CN" ? "导入已有课件" : "Import existing slides"}</h2>
            {doc.scenes.some(item => item.type === "slide" && (!item.payload.narration?.trim() || item.payload.narration_stale)) &&
              <button type="button" className={secondary} disabled={busy || dirty || !!pendingProposal}
                onClick={() => void perform(generateOutstandingNotes)}>
                {locale === "zh-CN" ? "生成缺失或待更新讲稿" : "Generate missing or outdated notes"}</button>}
          </div>
          <form className="grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end"
            onSubmit={event => { event.preventDefault(); void perform(importPpt); }}>
            <label className="ea-field">{locale === "zh-CN" ? "PowerPoint 文件" : "PowerPoint file"}
              <input ref={importInput} className={field} type="file" accept=".pptx" disabled={busy || dirty}
                onChange={event => {
                  setImportFile(event.target.files?.[0]);
                  importRequest.current = crypto.randomUUID();
                }} /></label>
            <label className="ea-field">{locale === "zh-CN" ? "插入位置" : "Destination"}
              <select className={field} value={importChapter} disabled={busy} onChange={event => setImportChapter(event.target.value)}>
                <option value="">{locale === "zh-CN" ? "新建章节" : "New chapter"}</option>
                {doc.curriculum.chapters.map(chapter => <option key={chapter.id} value={chapter.id}>{chapter.title}</option>)}
              </select></label>
            <button className={secondary} disabled={!importFile || busy || dirty || !!pendingProposal}>
              {locale === "zh-CN" ? "导入页面" : "Import pages"}</button>
          </form>
        </section>}
        </div>
        <section hidden={section !== "course-materials"} id="course-materials" className="ea-panel ea-panel-body">
          <PanelHeading title={t("Course materials")} />
          <CourseMaterials key={courseId} courseId={courseId} materials={materials} setMaterials={setMaterials} />
        </section>
        <div className="studio-group" hidden={section !== "course-stage"}>
        {doc.course_metadata.state === "draft" && <section className="ea-panel ea-panel-body space-y-3">
          <h2 className="text-lg font-semibold">{t("Add practice scene")}</h2>
          <form className="grid items-end gap-3 md:grid-cols-[1fr_1fr_2fr_auto]" onSubmit={(event) => {
            event.preventDefault();
            void perform(addLearningScene);
          }}>
            <label className="grid gap-1 text-sm">{t("Scene type")}<select className={field} value={sceneKind} onChange={(event) => setSceneKind(event.target.value as "interactive" | "pbl")}>
              <option value="interactive">{t("Interactive")}</option><option value="pbl">{t("Project")}</option>
            </select></label>
            <label className="grid gap-1 text-sm">{t("Chapter")}<select className={field} value={chapterId || doc.curriculum.chapters[0]?.id || ""}
              onChange={(event) => setChapterId(event.target.value)}>
              {doc.curriculum.chapters.length === 0 && <option value="">{t("New practice chapter")}</option>}
              {doc.curriculum.chapters.map((chapter) => <option key={chapter.id} value={chapter.id}>{chapter.title}</option>)}
            </select></label>
            <label className="grid gap-1 text-sm">{t("New scene title")}<input className={field} required maxLength={200} value={sceneTitle}
              onChange={(event) => setSceneTitle(event.target.value)} /></label>
            <button className={primary} disabled={busy || !!dirty || !!pendingProposal || !sceneTitle.trim()}>{t("Add scene")}</button>
          </form>
        </section>}
        {activePpt ? <PptPreview key={activePpt.jobId + ":" + activePpt.skill} selection={activePpt} onClose={() => setPreviewedPpt(undefined)} /> :
          doc.scenes.length > 0 ? <section id="course-stage" className="workspace-stage grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <aside className="ea-panel ea-panel-body workspace-scene-list self-start">
            <h2 className="mb-3 text-lg font-semibold">{t("Scenes")}</h2>
            {doc.curriculum.chapters.map((chapter) => <div className="mb-3" key={chapter.id}>
              <h3 className="mb-1 text-xs font-semibold text-slate-500">{chapter.title}</h3>
              {doc.scenes.filter((item) => item.chapter_id === chapter.id).map((item) => <button className="mb-1 block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-slate-100"
                aria-current={item.id === storedScene?.id ? true : undefined}
                type="button" disabled={busy || !!dirty || !!pendingProposal} key={item.id} onClick={() => void perform(() => openScene(item.id))}>
                <span className="mr-2 capitalize text-slate-500">{label(item.type)}</span>{scene?.id === item.id ? scene.title : item.title}
              </button>)}
            </div>)}
          </aside>

          {scene && editing ? <article className="ea-panel ea-panel-body min-w-0 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{t("Scene editor")}</h2>
              <div className="flex items-center gap-3 text-sm">
                <a className="font-medium text-teal-800 underline-offset-4 hover:underline" href="#course-ppt">{t("Course PPT")}</a>
                <p className="text-slate-500">{t("Revision {revision}", { revision: scene.revision })}</p>
              </div>
            </div>
            {editable && <form className="rounded-xl bg-teal-50 p-4" onSubmit={e=>{e.preventDefault();void perform(()=>author(false))}}>
              <label className="grid gap-2 text-sm font-semibold">{locale==="zh-CN"?"AI 局部创作 · 以当前场景为起点":"AI edit · selected scene"}
                <input className={field} maxLength={1200} value={command} disabled={busy||!!dirty} onChange={e=>setCommand(e.target.value)}
                  placeholder={locale==="zh-CN"?"例如，在本页后加入二分查找实验、重写为对比页或删除本页":"Insert a binary search lab, rewrite or delete this page"}/></label>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button className={primary} disabled={busy||!!dirty||!command.trim()}>{locale==="zh-CN"?"生成新草稿":"Create draft"}</button>
                <button className={secondary} type="button" disabled={busy||!!dirty} onClick={()=>void perform(()=>author(true))}>{locale==="zh-CN"?"撤销整版 AI 改动":"Restore parent draft"}</button>
                <small>{locale==="zh-CN"?"原版本保留，撤销会切回父版本。":"Undo switches the whole draft back."}</small>
              </div>
            </form>}
            {otherLanguageEdits && <div className="flex flex-wrap items-center gap-3 rounded-lg bg-amber-50 p-3 text-sm">
              <p>{t("Switch back to edit or save the pending changes.")}</p>
              <button className={secondary} type="button" onClick={() => resetEditor(snapshot(scene))}>{t("Discard changes")}</button>
            </div>}
            <label className="grid gap-1 text-sm">{t("Scene title")}<input className={field} maxLength={200} disabled={!editable || busy}
              value={proposal?.corrected.title ?? editing.title} onChange={(event) => setEditing({ ...editing, title: event.target.value })} /></label>
            {scene.type === "slide" ? <>
              <SlideCanvas elements={proposal ? slideElements(proposal.corrected.payload.elements ?? []) : elements} sources={slideSources} palette={doc.course_metadata.ppt_theme}
                background={editing.payload.canvas_background}
                selected={selected} select={editable && !busy ? setSelected : undefined} change={editable && !busy ? editElements : undefined} />
              {!!editing.payload.import_warnings?.length && <p role="status" className="rounded-md bg-amber-50 p-3 text-sm text-amber-900">
                {locale === "zh-CN" ? "请核对导入元素：" : "Review imported elements: "}{editing.payload.import_warnings.join(" · ")}
              </p>}
              {editable && !busy && <>
                <div className="flex flex-wrap items-center gap-2">
                  <button className={secondary} onClick={() => {
                    const id = "text-" + Date.now();
                    editElements([...elements, { id, type: "text", text: t("New text"), x: 100, y: 100, width: 300, height: 70, rotation: 0 }]);
                    setSelected([id]);
                  }}>{t("Add text")}</button>
                  <button className={secondary} disabled={!selected.length} onClick={() => { editElements(elements.filter((element) => !selected.includes(element.id))); setSelected([]); }}>{t("Remove selected")}</button>
                  {!!evidenceIds.length && <button className={secondary} disabled={dirty || !!pendingProposal}
                    onClick={() => void perform(async () => {
                      setFactCheck(await api<FactCheck>("/scenes/" + scene.id + "/fact-check", "POST", {
                        base_revision: scene.revision, locale,
                      }));
                    })}>{locale === "zh-CN" ? "核查原文证据" : "Verify source evidence"}</button>}
                  <button className={secondary} disabled={dirty || !!pendingProposal} onClick={() => void perform(async () => {
                    const copy = await api<{ id: string }>("/scenes/" + scene.id + "/duplicate", "POST", { base_revision: scene.revision, locale });
                    await loadDocument(version);
                    await openScene(copy.id);
                  })}>{locale === "zh-CN" ? "复制本页" : "Duplicate slide"}</button>
                  {(["up", "down"] as const).map(direction => <button key={direction} className={secondary}
                    disabled={dirty || !!pendingProposal || !doc.scenes.some(item => item.chapter_id === scene.chapter_id
                      && (direction === "up" ? item.order_no < scene.order_no : item.order_no > scene.order_no))}
                    onClick={() => void perform(async () => {
                      await api("/scenes/" + scene.id + "/position", "POST", { base_revision: scene.revision, locale, direction });
                      await loadDocument(version);
                      await openScene(scene.id);
                    })}>{direction === "up" ? (locale === "zh-CN" ? "上移本页" : "Move slide up")
                        : (locale === "zh-CN" ? "下移本页" : "Move slide down")}</button>)}
                  <button className={secondary} disabled={dirty || !!pendingProposal} onClick={() => {
                    if (!window.confirm(locale === "zh-CN" ? "删除当前草稿页及其讲稿？" : "Delete this draft slide and its speaker notes?")) return;
                    void perform(async () => {
                      const response = await request("/scenes/" + scene.id, "DELETE", { base_revision: scene.revision });
                      if (!response.ok) {
                        const body = await response.json();
                        throw new Error(typeof body.detail === "string" ? body.detail : response.statusText);
                      }
                      const neighbor = doc.scenes.find(item => item.chapter_id === scene.chapter_id &&
                        item.order_no > scene.order_no) ?? doc.scenes.find(item => item.id !== scene.id);
                      await loadDocument(version);
                      if (neighbor) await openScene(neighbor.id);
                      else { setStoredScene(undefined); setVariants({}); setDrafts({}); }
                    });
                  }}>{locale === "zh-CN" ? "删除本页" : "Delete slide"}</button>
                  <p className="text-xs text-slate-600">{t("Shift-click to select multiple elements.")}</p>
                </div>
                {active && selected.length === 1 && active.type === "text" && <label className="grid gap-1 text-sm">{t("Selected text")}
                  <textarea className={field} value={active.text ?? ""} onChange={(event) => editElements(elements.map((item) => item.id === active.id ? { ...item, text: event.target.value } : item))} />
                </label>}
                {factCheck?.revision === scene.revision && <section className="space-y-2 rounded-lg border border-slate-200 p-3 text-sm">
                  <h3 className="font-medium">{locale === "zh-CN" ? "证据核查结果" : "Source verification"}</h3>
                  {factCheck.issues.length === 0 && <p>{locale === "zh-CN" ? "在所查阅的摘录中未发现冲突。" : "No conflict was identified in the reviewed excerpts."}</p>}
                  {factCheck.issues.map((issue, index) => <div key={index} className="space-y-1 border-l-2 border-amber-500 pl-3">
                    <p className="font-medium">{issue.claim}</p><p>{issue.suggested_revision}</p>
                    {issue.evidence_ids.map(id => {
                      const item = doc.evidence_manifest.find(source => source.evidence_id === id);
                      return item && <p key={id} className="text-slate-600">{item.source_filename ?? item.section} {item.page_no ?? ""}</p>;
                    })}
                  </div>)}
                </section>}
                {active && selected.length === 1 && <label className="grid gap-1 text-sm">{locale === "zh-CN" ? "关联讲解段落" : "Linked narration paragraph"}
                  <select className={field} value={active.paragraph ?? ""} onChange={event => editElements(elements.map(item =>
                    item.id === active.id ? { ...item, paragraph: event.target.value === "" ? undefined : Number(event.target.value) } : item))}>
                    <option value="">{locale === "zh-CN" ? "无关联" : "No link"}</option>
                    {(editing.payload.narration ?? "").split(/\n\s*\n/).filter(Boolean).map((part, index) =>
                      <option key={index} value={index}>{index + 1} · {part.slice(0, 55)}</option>)}
                  </select>
                </label>}
                <div className="grid gap-1 text-sm">
                  <label htmlFor="scene-narration">{t("Narration")}</label>
                  {editing.payload.narration_stale && <p className="text-amber-800">{locale === "zh-CN"
                    ? "页面内容已更新，请修改或重新生成讲稿。" : "This slide changed. Revise or regenerate its speaker notes."}</p>}
                  <textarea id="scene-narration" className={field} rows={8} value={editing.payload.narration ?? ""}
                    onChange={(event) => setEditing({ ...editing, payload: { ...editing.payload, narration: event.target.value } })} />
                  <button className={secondary + " justify-self-start"} disabled={dirty || !!pendingProposal} onClick={() => void perform(async () => {
                    await api("/scenes/" + scene.id + "/narration", "POST", { base_revision: scene.revision, locale });
                    await loadDocument(version);
                    await openScene(scene.id);
                    setStatus("Speaker notes ready");
                  })}>{locale === "zh-CN" ? "生成本页讲稿" : "Generate notes for this slide"}</button>
                </div>
              </>}
              {!editable && (proposal?.corrected.payload.narration ?? editing.payload.narration) && <div className="space-y-1 text-sm">
                <p className="font-medium">{t("Narration")}</p>
                <p className="whitespace-pre-wrap">{proposal?.corrected.payload.narration ?? editing.payload.narration}</p>
              </div>}
            </> : scene.type === "quiz" ? <QuizEditor payload={proposal?.corrected.payload ?? editing.payload}
              onChange={editable && !busy ? (payload) => setEditing({ ...editing, payload }) : undefined} /> :
              <label className="grid gap-1 text-sm">{t("Scene payload")}
              <textarea className={field + " min-h-56 font-mono"} disabled={!editable || busy}
                value={proposal ? JSON.stringify(proposal.corrected.payload, null, 2) : payloadText} onChange={(event) => setPayloadText(event.target.value)} />
            </label>}
            {doc.course_metadata.state === "draft" && !otherLanguageEdits && <div className="space-y-3">
              {!quizIsValid && <p className="text-sm text-rose-800">{t("Enter a question and at least two distinct options for each choice question.")}</p>}
              {proposal && <><h3 className="font-semibold">{t("Review AI proposal")}</h3><Diff changes={proposal.diff} quiz={scene.type === "quiz"} /></>}
              {!proposal && changes.length > 0 && <Diff changes={changes} quiz={scene.type === "quiz"} />}
              {(dirty || proposal) && <div className="flex gap-2">
                <button className={primary} disabled={busy || !editing.title.trim() || (!proposal && !quizIsValid)} onClick={() => void perform(save)}>{proposal ? t("Approve and save") : t("Save revision")}</button>
                <button className={secondary} disabled={busy} onClick={() => resetEditor(snapshot(scene))}>{t("Discard changes")}</button>
              </div>}
              {!dirty && !proposal && <form className="grid items-end gap-2 md:grid-cols-[1fr_auto]" onSubmit={(event) => {
                event.preventDefault();
                void perform(async () => {
                  setProposal(await api<Proposal>("/scenes/" + scene.id + "/proposals", "POST", {
                    instruction, ...(scene.type === "slide" && selected.length ? { element_ids: selected } : {}),
                    ...(localized ? { locale } : {}),
                  }));
                  setSelected([]);
                  setStatus("AI proposal ready for review");
                });
              }}>
                <label className="grid gap-1 text-sm">{t("Edit with AI")}<input className={field} required maxLength={2000} value={instruction}
                  onChange={(event) => setInstruction(event.target.value)} placeholder={t("Simplify the second example")} /></label>
                <button className={secondary} disabled={busy || !instruction.trim()}>{t("Preview proposal")}</button>
              </form>}
            </div>}
            {history.length > 0 && <details className="border-t border-slate-200 pt-3">
              <summary className="cursor-pointer font-semibold">{t("Revision history")}</summary>
              {history.map((item) => <div className="mt-3 grid gap-2" key={item.revision}><p className="text-sm">{t("Revision {revision}", { revision: item.revision })} · {label(item.actor_type)}</p><Diff changes={item.diff} quiz={scene.type === "quiz"} /></div>)}
            </details>}
          </article> : <div>
            {loadingLocalized && translationError?.key === localizationPath ?
              <Feedback state="error" title={t("Could not load scene")} detail={errorText(translationError.detail)}
                action={<button className={secondary} type="button" onClick={() => {
                  setTranslationError(undefined);
                  setTranslationRetry((value) => value + 1);
                }}>{t("Retry")}</button>} /> :
              <Feedback state={loadingLocalized ? "loading" : "empty"}
                title={t(loadingLocalized ? "Loading scene in the selected language…" : "Select a scene to preview or edit it.")} />}
          </div>}
        </section> : <section id="course-stage">
          <Feedback state="empty" title={t("No scenes yet")} detail={t("Generate a course draft or add a practice scene.")} />
        </section>}
        </div>
        <div className="studio-group" hidden={section !== "course-operations"}>
        <CourseOperations courseId={courseId} versionId={version} canExport={doc.scenes.length > 0} />
        {doc.evidence_manifest.length > 0 && <details className="ea-panel ea-panel-body">
          <summary className="cursor-pointer font-semibold">{t("Course sources")}</summary>
          {doc.evidence_manifest.map((item) => <blockquote key={item.evidence_id} className="mt-3 border-l-2 border-indigo-200 pl-3 text-sm">
            {item.page_no != null && <p className="mb-1 font-medium">{t("Page {page}", { page: item.page_no })}</p>}
            {item.source_url && <a className="ea-link block" href={item.source_url}>{item.source_filename}</a>}{item.text}
          </blockquote>)}
        </details>}
        </div>
      </div>
    </main>
  );
}
