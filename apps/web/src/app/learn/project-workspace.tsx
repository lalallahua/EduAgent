import type { SaveDraft } from "./use-draft";
import { useEffect, useImperativeHandle, useMemo, useState } from "react";
import { CodeEditor } from "./editor";
import type { LectureLoad } from "./lecture-player";
import { useLanguage } from "@/app/language";

type Case = { name: string; input: unknown; expected: unknown; actual: unknown; passed: boolean; stderr: string };
type Execution = {
  attempt: string; revision: number; stage?: string; action: "test" | "preview" | "command";
  checks?: Case[]; command?: string; stdout?: string; stderr?: string; exit?: number; passed?: boolean;
};
type Workspace = {
  plan?:string;
  revision: number; files: Record<string, string>; entry: string; preview?: string | null;
  stage?: string; stages?: string[]; completed?: boolean; runs: Execution[]; latest?: Execution;
  learning_report?: {
    acceptance?:{attempts:number;help_turns:number;checks:number;passed_checks:number;revision:number};
    summary: { completedMilestones: number; totalMilestones: number; completedSteps: number; totalSteps: number };
    milestones: {id: string; title: string; status: string; stages: string[]}[];
  };
};

const button = "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium disabled:opacity-45";
const textInput = "min-w-0 rounded-md border border-slate-300 px-3 py-2 text-sm";

export function ProjectWorkspace({ path, load, ask, save, onFailure }: {
  onFailure?:(revision:number)=>void;
  save: SaveDraft;
  path: string; load: LectureLoad; ask: (message: string, coach?: string) => void;
}) {
  const { t, locale, errorText } = useLanguage();
  const [workspace, setWorkspace] = useState<Workspace>();
  const [files, setFiles] = useState<Record<string, string>>({});
  const [active, setActive] = useState("");
  const [fileName, setFileName] = useState("");
  const [plan,setPlan]=useState("");
  const [command, setCommand] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState(false);

  useEffect(() => {
    let active = true;
    void load(path).then((response) => response.json()).then((value: Workspace) => {
      if (!active) return;
      setWorkspace(value);
      setFiles(value.files);
      setPlan(value.plan??"");
      setActive(value.entry);
    }).catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [path, load]);

  const dirty = useMemo(() => workspace ? Object.keys(files).filter((key) => files[key] !== workspace.files[key]) : [], [files, workspace]);
  const changed = (workspace && plan.trim()!==(workspace.plan??"")) || dirty.length > 0 || (!!workspace && Object.keys(files).length !== Object.keys(workspace.files).length);

  async function persist(value: Workspace) {
    if (!changed && value.revision) return value;
    const response = await load(path, { revision: value.revision, files, plan }, { method: "PATCH" });
    const next: Workspace = { ...value, ...await response.json() };
    setWorkspace(next);
    return next;
  }

  useImperativeHandle(save, () => async () => {
    if (busy) throw new Error(locale === "zh-CN" ? "请等待项目操作完成后再离开。" : "Wait for the project operation to finish.");
    if (!workspace || !changed) return;
    setBusy(true);
    try {
      await persist(workspace);
    } finally {
      setBusy(false);
    }
  });

  async function perform(action: "save" | Execution["action"]) {
    if (!workspace) return;
    setBusy(true);
    setError("");
    try {
      const next = await persist(workspace);
      if (action === "save") return;
      const response = await load(path, { revision: next.revision, action, command, attempt: crypto.randomUUID() });
      const updated: Workspace = await response.json();
      setWorkspace(updated);
      if(action==="test" && updated.runs.find(run=>run.action==="test")?.passed===false) onFailure?.(updated.revision);
      if (action === "preview") setPreview(true);
      if (action === "command") {
        setCommand("");
        setFiles(updated.files);
        if (!(active in updated.files)) setActive(updated.entry);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  const latestCheck = workspace?.runs.find((item) => item.action === "test");
  const lastPreview = workspace?.runs.find((item) => item.action === "preview")?.checks?.[0];
  const commandLog = workspace?.runs.filter((item) => item.action === "command") ?? [];
  const rgb = Array.isArray(lastPreview?.actual) && lastPreview.actual.length === 3 &&
    lastPreview.actual.every((value: unknown) => typeof value === "number" && value >= 0 && value <= 255)
    ? "rgb(" + lastPreview.actual.join(",") + ")" : undefined;
  const report = workspace?.learning_report;
  const locked = busy || !!workspace?.completed;
  return <section className="space-y-4 rounded-xl border border-slate-200 p-4" aria-label={t("Project workspace")}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="font-semibold">{t("Project workspace")}</h4>
      {workspace && <span className="text-xs text-slate-600">{t("Revision {revision}", { revision: workspace.revision })}</span>}
    </div>
    {error && <p role="alert" className="text-sm text-rose-800">{errorText(error)}</p>}
    {!workspace && !error && <p role="status">{t("Loading classroom…")}</p>}
    {workspace && <>
      <div className="rounded-xl bg-[#102b39] p-4 text-white">
        <p className="text-xs font-semibold tracking-widest text-teal-200">{locale==="zh-CN"?"项目指导":"PROJECT COACHING"}</p>
        <label className="mt-3 block">
          <textarea className="w-full rounded-lg border border-white/20 bg-white/10 px-3 py-2 text-sm text-white placeholder:text-slate-300" rows={2}
            maxLength={900} aria-label={locale==="zh-CN"?"我的实施方案":"My plan"} disabled={locked} value={plan}
            placeholder={locale==="zh-CN"?"写下你的实现思路和验收条件，交给规划师审阅…":"Write a plan and acceptance criteria for the planner…"}
            onChange={e=>setPlan(e.target.value)}/>
        </label>
        <div className="mt-2 grid gap-2 sm:grid-cols-4">
          {[
            ["mentor","讨论目标","Discuss","请带我明确验收标准","Clarify the acceptance criteria"],
            ["planner","审阅计划","Plan","审阅我保存的方案，指出风险并规划本阶段","Plan this stage and identify risks"],
            ["coder","定位问题","Debug","请结合当前代码与测试定位一个问题","Trace one issue using my code and tests"],
            ["reviewer","复盘迁移","Review","复盘测试结果并提出一个迁移问题","Review results and ask one transfer question"]
          ].map(([role,zh,en,query,english],i)=><button key={role} disabled={busy} type="button"
            className="rounded-lg border border-white/20 bg-white/10 p-3 text-left text-sm hover:bg-white/20"
            onClick={async()=>{
              setBusy(true);setError("");
              try {
                if(!workspace.completed)await persist(workspace);
                ask((locale==="zh-CN"?query:english)+" · "+workspace.stage,role);
              }catch(reason){setError(String(reason))}finally{setBusy(false)}
            }}><span className="mr-2 text-teal-200">0{i+1}</span>{locale==="zh-CN"?zh:en}</button>)}
        </div>
      </div>
      {!!workspace.stages?.length && <ol className="flex flex-wrap gap-2 text-sm" aria-label={t("Milestones")}>
        {workspace.stages.map((stage, index) => <li key={stage} aria-current={workspace.stage === stage ? "step" : undefined}
          className={workspace.stage === stage ? "rounded-lg bg-teal-800 px-3 py-2 text-white" : "rounded-lg bg-slate-100 px-3 py-2"}>
          {index + 1} · {stage}</li>)}
      </ol>}
      <div className="flex flex-wrap items-center gap-2">
        <form className="flex flex-wrap gap-2" onSubmit={(event) => {
          event.preventDefault();
          const path = fileName.trim();
          if (path in files) { setActive(path); return; }
          setFiles({ ...files, [path]: "" });
          setActive(path);
          setFileName("");
        }}>
          <input className={textInput} aria-label={t("New project file")} placeholder="notes.md"
            value={fileName} disabled={locked} onChange={(event) => setFileName(event.target.value)} />
          <button className={button} disabled={locked || !fileName.trim()}>{t("Add file")}</button>
        </form>
        <button className={button} type="button" disabled={locked || !changed} onClick={() => void perform("save")}>{t("Save files")}</button>
      </div>
      <div className="flex flex-wrap gap-2">{Object.keys(files).map(file=>
        <button type="button" className="ea-button aria-pressed:bg-emerald-100" aria-pressed={file===active}
          key={file} onClick={()=>setActive(file)}>{file}{dirty.includes(file)?" •":""}</button>)}</div>
      <p className="text-xs text-slate-600">{locale==="zh-CN"?"评测入口":"Graded entry"} · <code>{workspace.entry}</code> · {locale==="zh-CN"?"请保留初始导出签名":"Keep the original export signature"}</p>
      <CodeEditor key={active+":"+workspace.revision} file={active} text={files[active]} locked={locked}
        change={text=>setFiles(prev=>({...prev,[active]:text}))}
        save={()=>{if(changed&&!locked)void perform("save")}}/>
      <div className="flex flex-wrap gap-2">
        <button className={button} type="button" disabled={busy} onClick={() => void perform("preview")}>{t("Run preview")}</button>
        <button className={button} type="button" disabled={locked} onClick={() => void perform("test")}>{t("Run project tests")}</button>
        <button className={button} type="button" disabled={busy} onClick={() => ask(
          (locale === "zh-CN"
            ? "请作为项目导师，针对当前里程碑和我的作品给一个可操作提示。需要时在讲解板上画出原理。"
            : "Act as my project mentor. Give one hint grounded in my current milestone and work. Use the explanation board if a diagram helps.")
          + "\n" + workspace.stage + "\n" + active + "\n" + (files[active] ?? "").slice(0, 800) +
          "\n" + JSON.stringify(latestCheck?.checks ?? []).slice(0, 700),
        )}>{t("Ask for project help")}</button>
      </div>
      {preview && <div className="space-y-2 rounded-lg border border-slate-200 p-3" aria-label={t("Project preview")}>
        {workspace.preview && <iframe className="h-64 w-full" sandbox="allow-scripts" title={t("Project preview")}
          srcDoc={'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:;">' +
            (workspace.files[workspace.preview] ?? "")} />}
        {rgb && <div className="h-16 rounded-md border border-slate-200" role="img" aria-label={rgb} style={{ backgroundColor: rgb }} />}
        {lastPreview && <pre className="overflow-auto text-xs">{JSON.stringify(lastPreview.actual)}
          {lastPreview.stderr && "\n" + lastPreview.stderr}</pre>}
      </div>}
      <details className="space-y-2 rounded-lg border border-slate-200 p-3">
        <summary className="cursor-pointer text-sm font-medium">{t("Project terminal")}</summary>
        <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); void perform("command"); }}>
          <input className={textInput + " flex-1 font-mono"} aria-label={t("Shell command")} placeholder="ls"
            maxLength={500} value={command} onChange={(event) => setCommand(event.target.value)} />
          <button className={button} disabled={busy || !command.trim()}>{t("Run command")}</button>
        </form>
        {!!commandLog.length && <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-slate-950 p-3 text-xs text-white">
          {commandLog.map((item) => ["$ " + item.command, item.stdout, item.stderr, "[" + item.exit + "]"].filter(Boolean).join("\n")).join("\n\n")}
        </pre>}
      </details>
      {report && workspace.completed && <section className="project-summary space-y-2">
        <h5 className="font-semibold">{t("Project report")}</h5>
        <p>{locale === "zh-CN" ? "已完成里程碑" : "Milestones completed"} · {report.summary.completedMilestones}/{report.summary.totalMilestones}</p>
        {report.acceptance && <p className="rounded-lg bg-teal-50 p-3 text-sm text-teal-900">
          {locale==="zh-CN"?"最终验收":"Final checks"} · {report.acceptance.passed_checks}/{report.acceptance.checks}
          {" · "}{locale==="zh-CN"?"提交":"Attempts"} {report.acceptance.attempts}
          {" · "}{locale==="zh-CN"?"项目内 AI 回复":"AI replies during project"} {report.acceptance.help_turns}
          {" · v"}{report.acceptance.revision}</p>}
        <ul className="space-y-1">
          {report.milestones.map((item) => <li key={item.id}>
            {t(item.id === "plan" ? "Plan the channel change" : item.id === "build" ? "Build and test the result" : item.title)}
            {" · " + (item.status === "completed" ? t("Completed") : t("Try again"))}
          </li>)}
        </ul>
      </section>}
      {latestCheck && <div className="space-y-2 rounded-lg border border-slate-200 p-3" aria-live="polite">
        <h5 className="text-sm font-semibold">{t("Project report")} · {t(latestCheck.passed ? "Passed" : "Try again")}</h5>
        <ul className="space-y-2 text-xs">{latestCheck.checks?.map((item) => <li key={item.name} className="rounded bg-slate-50 p-2">
          <p className="font-semibold">{t(item.name)} · {t(item.passed ? "Passed" : "Try again")}</p>
          <p className="break-words font-mono">{JSON.stringify(item.input)} → {JSON.stringify(item.actual)}
            {!item.passed && " (" + t("Expected") + " " + JSON.stringify(item.expected) + ")"}</p>
          {item.stderr && <pre className="max-h-28 overflow-auto whitespace-pre-wrap">{item.stderr}</pre>}
        </li>)}</ul>
      </div>}
    </>}
  </section>;
}
