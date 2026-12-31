import { useLanguage } from "@/app/language";
import { useEffect, useState } from "react";

import { api, downloadFile as file } from "@/lib/studio-api";
import { Feedback, PanelHeading, StatusPill } from "@/lib/ui";

type Tool = { name: string; description: string; approval: boolean; available: boolean };
type ToolResult = { status: string; approval_id?: string; result?: unknown; trace_id: string };
type Trace = { id: string; operation: string; kind: string; status: string; latency_ms: number | null };
type PilotRow = { mean_transfer?: number; transfer_samples?: number; first_sentence_p95_ms?: number; candidate?: string; policy: string; locale: string; turns: number; p95_ms: number | null;
  provider_cost: number | null; retest_samples: number; mean_retest: number | null };
type BlindCase = { case_id: string; question: string; options: { answer: string; profile?: string }[];
  rating?: { correctness: number[]; helpfulness: number[] } };
type Eval = { grounding_judge?: { samples: number; faithful: number | null; relevant: number | null; completed: number | null }; citations?: {total: number; with_page: number}; reviewed_router?: {train_samples: number; held_out_samples: number; covered_held_out: number; match: number | null; baseline_match: number | null; pilot_eligible: boolean}; blind_cases?: BlindCase[]; held_out_quality?: Record<string, {samples: number; macro_f1: number | null}>; eval_id: string; trajectories: number; pilot?: PilotRow[]; ablations: Record<string, {
  metric: string; variants: Record<string, { samples: number; value: number | null; mean_ms?: number | null }>;
}> };
type Suggestion = { scene_id: string; title: string; kind: string; average_score: number; samples: number; suggestion: string };
type ExportJob = { id: string; format: string; status: string; error: string | null; trace_id: string };

type Operations = {
  providers: { name: string; model: string; priced: boolean }[];
  daily_requests_per_actor: number;
  traces: { kind: string; status: string; count: number; p95_ms: number | null }[];
  provider_usage: { provider: string | null; model: string | null; calls: number; tokens: number; estimated_cost: number; p95_ms: number | null }[];
  runs: { status: string; count: number }[];
};

const button = "ea-button";
const input = "ea-input";

function Details({ title, children }: { title: string; children: React.ReactNode }) {
  return <details className="rounded-xl border border-slate-200 bg-white p-4">
    <summary className="cursor-pointer font-semibold">{title}</summary>
    <div className="mt-4 space-y-3">{children}</div>
  </details>;
}

function Result({ value }: { value: unknown }) {
  return <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-md bg-slate-100 p-3 text-xs">
    {JSON.stringify(value, null, 2)}
  </pre>;
}

function MetricTable({ heading, columns, rows }: {
  heading: string; columns: string[]; rows: (string | number)[][];
}) {
  const { t } = useLanguage();
  return <div className="overflow-x-auto rounded-md border border-slate-200">
    <table className="w-full text-left text-sm">
      <caption className="px-3 py-2 text-left font-semibold">{heading}</caption>
      <thead className="bg-slate-50"><tr>{columns.map((column) =>
        <th key={column} scope="col" className="whitespace-nowrap px-3 py-2">{column}</th>)}</tr></thead>
      <tbody>
        {rows.map((row, index) => <tr className="border-t border-slate-100" key={index}>
          {row.map((value, column) => <td className="px-3 py-2" key={column}>{value}</td>)}
        </tr>)}
        {!rows.length && <tr><td colSpan={columns.length} className="px-3 py-2 text-slate-500">{t("No data")}</td></tr>}
      </tbody>
    </table>
  </div>;
}

function OperationsMetrics({ metrics }: { metrics: Operations }) {
  const { t, label } = useLanguage();
  const latency = (ms: number | null) => ms == null ? "—" : Math.round(ms) + " ms";
  return <div className="space-y-3">
    <p className="text-sm">{t("Daily requests per user")} · {metrics.daily_requests_per_actor}</p>
    <MetricTable heading={t("Providers")} columns={[t("Provider"), t("Model"), t("Pricing")]}
      rows={metrics.providers.map((row) => [row.name, row.model, t(row.priced ? "Configured" : "Unconfigured")])} />
    <MetricTable heading={t("Provider usage")} columns={[t("Provider"), t("Model"), t("Calls"), t("Tokens"), t("Estimated cost"), t("P95 latency")]}
      rows={metrics.provider_usage.map((row) => [row.provider ?? "—", row.model ?? "—", row.calls, row.tokens, row.estimated_cost, latency(row.p95_ms)])} />
    <MetricTable heading={t("Run status")} columns={[t("Status"), t("Count")]}
      rows={metrics.runs.map((row) => [label(row.status), row.count])} />
    <MetricTable heading={t("Trace metrics")} columns={[t("Type"), t("Status"), t("Count"), t("P95 latency")]}
      rows={metrics.traces.map((row) => [label(row.kind), label(row.status), row.count, latency(row.p95_ms)])} />
  </div>;
}

export function CourseOperations({ courseId, versionId, canExport }: {
  courseId: string; versionId: string; canExport: boolean;
}) {
  const { t, label, errorText, locale } = useLanguage();
  const root = "/courses/" + courseId;
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [format, setFormat] = useState("html");
  const [job, setJob] = useState<ExportJob>();
  const [tools, setTools] = useState<Tool[]>([]);
  const [tool, setTool] = useState("");
  const [args, setArgs] = useState("{}");
  const [result, setResult] = useState<ToolResult>();
  const [traces, setTraces] = useState<Trace[]>([]);
  const [trace, setTrace] = useState<Trace>();
  const [detail, setDetail] = useState<unknown>();
  const [accepted, setAccepted] = useState(true);
  const [correctAction, setCorrectAction] = useState("");
  const [correctRole, setCorrectRole] = useState("");
  const [correctMessage, setCorrectMessage] = useState("");
  const [report, setReport] = useState<Eval>();
  const [recommendations, setRecommendations] = useState<Suggestion[]>([]);
  const [ops, setOps] = useState<Operations>();
  const [candidate, setCandidate] = useState("");
  const [profile, setProfile] = useState("history");
  const [percent, setPercent] = useState(0);

  async function act(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    setStatus("");
    try { await work(); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }

  const jobId = job?.id;
  const jobStatus = job?.status;
  useEffect(() => {
    if (!jobId || (jobStatus !== "queued" && jobStatus !== "processing")) return;
    let active = true;
    const timer = window.setInterval(() => {
      void api<ExportJob>("/exports/" + jobId).then((data) => { if (active) setJob(data); })
        .catch((err: Error) => { if (active) setError(err.message); });
    }, 1800);
    return () => { active = false; window.clearInterval(timer); };
  }, [jobId, jobStatus]);

  return <section id="course-operations" className="ea-panel ea-panel-body grid gap-4">
    <PanelHeading title={t("Course operations")} />
    {error && <Feedback state="error" title={errorText(error)} />}
    {busy ? <Feedback state="loading" title={t("Working…")} /> : status && <Feedback state="success" title={t(status)} />}

    <Details title={t("Export this version")}>
      <div className="flex flex-wrap items-center gap-2">
        <select className={input} aria-label={t("Export format")} value={format} onChange={(event) => setFormat(event.target.value)}>
          {["html", "zip", "mp4"].map((item) => <option key={item} value={item}>{item.toUpperCase()}</option>)}
        </select>
        <button className={button} disabled={busy || !canExport || jobStatus === "queued" || jobStatus === "processing"} onClick={() => void act(async () => {
          setJob(await api<ExportJob>("/exports", "POST", { course_id: courseId, version_id: versionId, format, locale }));
        })}>{t("Start export")}</button>
        {job?.status === "success" && <button className={button} disabled={busy}
          onClick={() => void act(() => file("/exports/" + job.id + "/file", "course." + job.format))}>
          {t("Download {format}", { format: job.format.toUpperCase() })}
        </button>}
      </div>
      {job && <p className="text-sm capitalize" role="status">{t("Export:")} <StatusPill state={job.status}>{label(job.status)}</StatusPill>{job.error ? " · " + errorText(job.error) : ""}</p>}
    </Details>

    <Details title={t("Course tools")}>
      {!tools.length && <button className={button} disabled={busy} onClick={() => void act(async () => {
        setTools(await api<Tool[]>(root + "/tools"));
      })}>{t("Discover tools")}</button>}
      {tools.length > 0 && <form className="grid max-w-2xl gap-2" onSubmit={(event) => {
        event.preventDefault();
        void act(async () => { setResult(await api<ToolResult>(root + "/tools", "POST", { name: tool, arguments: JSON.parse(args) })); });
      }}>
        <label className="grid gap-1 text-sm">{t("Tool")}<select className={input} value={tool} onChange={(event) => {
          const selected = event.target.value;
          setTool(selected);
          setArgs(JSON.stringify(
            selected === "knowledge.search_course" ? { query: "" } :
              selected === "knowledge.get_source" ? { evidence_id: "" } :
              selected === "github.create_issue" ? { title: "", body: "" } : {}, null, 2));
          setResult(undefined);
        }}>
          <option value="">{t("Choose a tool")}</option>
          {tools.map((item) => <option key={item.name} value={item.name} disabled={!item.available}>{item.approval ? t("{tool} · approval required", { tool: label(item.name) }) : label(item.name)}</option>)}
        </select></label>
        {tool && <p className="text-sm text-slate-600">{t(tools.find((item) => item.name === tool)?.description ?? "")}</p>}
        <label className="grid gap-1 text-sm">{t("Arguments")}<textarea className={input + " min-h-20 font-mono"} value={args}
          onChange={(event) => setArgs(event.target.value)} /></label>
        <button className={button + " justify-self-start"} disabled={busy || !tool}>{tools.find((item) => item.name === tool)?.approval ? t("Request approval") : t("Run tool")}</button>
      </form>}
      {result?.approval_id && result.status === "pending" && <div className="flex items-center gap-2">
        <p className="text-sm">{t("Approve this external write?")}</p>
        {[true, false].map((approve) => <button className={button} key={String(approve)} disabled={busy} onClick={() => void act(async () => {
          setResult(await api<ToolResult>(root + "/tool-approvals/" + result.approval_id, "POST", { approve }));
        })}>{approve ? t("Approve") : t("Decline")}</button>)}
      </div>}
      {result && <Result value={result} />}
    </Details>

    <Details title={t("Trace review")}>
      <button className={button} disabled={busy} onClick={() => void act(async () => {
        setTraces(await api<Trace[]>(root + "/traces"));
      })}>{t("Load traces")}</button>
      {traces.length > 0 && <label className="grid gap-1 text-sm">{t("Trace")}
        <select className={input} value={trace?.id ?? ""} onChange={(event) => {
          const selected = traces.find((item) => item.id === event.target.value);
          setTrace(selected);
          setDetail(undefined);
          if (selected) void act(async () => setDetail(await api(root + "/traces/" + selected.id)));
        }}>
          <option value="">{t("Choose a trace")}</option>
          {traces.map((item) => <option key={item.id} value={item.id}>{label(item.operation)} · {label(item.status)} · {item.id.slice(0, 8)}</option>)}
        </select>
      </label>}
      {detail != null && <Result value={detail} />}
      {trace?.operation === "classroom.turn" && <form className="grid gap-2" onSubmit={(event) => {
        event.preventDefault();
        void act(async () => {
          await api(root + "/traces/" + trace.id + "/review", "POST", {
            accepted, correct_action: correctAction || null, correct_role: correctRole || null,
            correct_message: correctMessage || null,
          });
          setStatus("Trajectory review saved");
        });
      }}>
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={accepted}
          onChange={(event) => setAccepted(event.target.checked)} /> {t("Accept trajectory for evaluation")}</label>
        <label className="grid gap-1 text-sm">{t("Corrected action")}<select className={input} value={correctAction}
          onChange={(event) => setCorrectAction(event.target.value)}>
          <option value="">{t("Keep recorded action")}</option>
          {["explain", "remediate", "question", "review", "advance", "debate", "end_discussion"].map((value) => <option key={value} value={value}>{label(value)}</option>)}
        </select></label>
        <label className="grid gap-1 text-sm">{t("Corrected role")}<select className={input} value={correctRole}
          onChange={(event) => setCorrectRole(event.target.value)}>
          <option value="">{t("Keep recorded role")}</option>
          <option value="teacher">{t("AI Teacher")}</option>
          <option value="ta">{t("AI Teaching Assistant")}</option>
          <option value="classmate">{t("AI Classmate")}</option>
        </select></label>
        <label className="grid gap-1 text-sm">{t("Corrected response")}<textarea className={input} maxLength={5000} value={correctMessage}
          onChange={(event) => setCorrectMessage(event.target.value)} /></label>
        <button className={button + " justify-self-start"} disabled={busy}>{t("Save review")}</button>
      </form>}
    </Details>

    <Details title={t("Learning feedback and evaluation")}>
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy} onClick={() => void act(async () => {
          setRecommendations(await api<Suggestion[]>(root + "/feedback"));
          setStatus("Course feedback loaded");
        })}>{t("Load course feedback")}</button>
        <button className={button} disabled={busy} onClick={() => void act(async () => {
          setReport(await api<Eval>(root + "/evals", "POST", { judge_grounding: true }));
        })}>{t("Run offline evaluation")}</button>
        <button className={button} disabled={busy} onClick={() => void act(async () => {
          setReport(await api<Eval>(root + "/evals", "POST", { live_director: true }));
        })}>{t("Compare teaching policies")}</button>
        {([["sft", "SFT data"], ["preference", "Preference data"], ["rl", "RL data"]] as const)
          .map(([kind, text]) => <button className={button} disabled={busy} key={kind}
            onClick={() => void act(() => file(root + "/datasets/" + kind, kind + ".jsonl"))}>{t(text)} · JSONL</button>)}
      </div>
      {recommendations.map((item) => <article className="rounded-lg bg-indigo-50 p-3 text-sm" key={item.scene_id + item.kind}>
        <p className="font-semibold">{item.title} · {t("{score}% across {count} attempts", { score: Math.round(item.average_score * 100), count: item.samples })}</p>
        <p className="mt-1">{t(item.suggestion)}</p>
      </article>)}
      {report && <div className="space-y-3">
        <p className="text-sm font-medium">{t("Evaluated {count} classroom trajectories", { count: report.trajectories })}</p>
        {report.blind_cases?.map(c => <form key={report.eval_id + c.case_id} className="space-y-3 rounded-xl bg-slate-50 p-4"
          onSubmit={event => {
            event.preventDefault();
            const fields = new FormData(event.currentTarget);
            const scores = (field: string) => c.options.map((_, i) => Number(fields.get(field + i)));
            void act(async () => setReport(await api<Eval>(root + "/evals/" + report.eval_id + "/rating", "POST", {
              case_id: c.case_id, correctness: scores("accuracy"), helpfulness: scores("help")
            })));
          }}>
          <h4 className="font-semibold">{locale === "zh-CN" ? "回答盲评" : "Blind response review"}</h4><p>{c.question}</p>
          {c.options.map((option, i) => <section key={i} className="rounded-lg border bg-white p-3 text-sm">
            <strong>{String.fromCharCode(65 + i)} {option.profile && label(option.profile)}</strong><p>{option.answer}</p>
            {(["accuracy", "help"] as const).map((field, k) => <label key={field} className="mr-3 inline-flex items-center gap-1">
              {locale === "zh-CN" ? ["回答正确", "提示合适"][k] : ["Correct answer", "Helpful guidance"][k]}
              <select name={field + i} required disabled={!!c.rating} defaultValue={c.rating ? String((k ? c.rating.helpfulness : c.rating.correctness)[i]) : ""}>
                <option value="">—</option><option value="1">{locale === "zh-CN" ? "是" : "Yes"}</option>
                <option value="0">{locale === "zh-CN" ? "否" : "No"}</option>
              </select></label>)}
          </section>)}
          {!c.rating && <button className={button} disabled={busy}>{locale === "zh-CN" ? "保存评分并显示策略" : "Save ratings and reveal policies"}</button>}
        </form>)}
        {report.reviewed_router && <MetricTable heading={locale === "zh-CN" ? "教师审阅样本路由" : "Reviewed classroom router"}
          columns={[locale === "zh-CN" ? "策略" : "Policy", locale === "zh-CN" ? "匹配率" : "Match", t("Samples")]}
          rows={[
            [locale === "zh-CN" ? "课堂基线" : "Classroom baseline", report.reviewed_router.baseline_match?.toFixed(3) ?? "—", report.reviewed_router.held_out_samples],
            [locale === "zh-CN" ? "审阅样本路由" : "Reviewed router", report.reviewed_router.match?.toFixed(3) ?? "—", report.reviewed_router.held_out_samples],
          ]} />}
        {report.held_out_quality && <MetricTable heading={locale === "zh-CN" ? "独立留出集" : "Held-out evaluation"}
          columns={[locale === "zh-CN" ? "维度" : "Dimension", "Macro F1", locale === "zh-CN" ? "样本数" : "Samples"]}
          rows={Object.entries(report.held_out_quality).map(([name, stat]) => [label(name), stat.macro_f1?.toFixed(3) ?? "—", stat.samples])} />}
        {report.grounding_judge && <p className="text-sm">
          {t("Grounding judgment")} · {t("Samples")} {report.grounding_judge.samples} ·
          {t("Faithfulness")} {report.grounding_judge.faithful ?? "—"} ·
          {t("Relevance")} {report.grounding_judge.relevant ?? "—"} ·
          {t("Task completion")} {report.grounding_judge.completed ?? "—"}
        </p>}
        {report.citations && <p className="text-sm">
          {locale === "zh-CN" ? "带页码的引用" : "Citations with page numbers"} · {report.citations.with_page}/{report.citations.total}
        </p>}
        {report.pilot && <MetricTable heading={t("Pilot classroom results")}
          columns={[t("Policy"), t("Language"), t("Turns"), locale === "zh-CN" ? "首句 P95" : "First sentence P95", t("P95 latency"), locale === "zh-CN" ? "回合平均成本" : "Mean cost per turn", t("Independent retest"), locale === "zh-CN" ? "迁移测验" : "Transfer assessment"]}
          rows={report.pilot.map((row) => [row.candidate ? label(row.policy) + " · " + row.candidate : label(row.policy), row.locale, row.turns, row.first_sentence_p95_ms == null ? "—" : row.first_sentence_p95_ms + " ms",
            row.p95_ms == null ? "—" : row.p95_ms + " ms", row.provider_cost ?? "—",
            row.mean_retest == null ? "—" : Math.round(row.mean_retest * 100) + "% (" + row.retest_samples + ")",
            row.mean_transfer == null ? "—" : Math.round(row.mean_transfer * 100) + "% (" + row.transfer_samples + ")"])} />}
        <div className="grid gap-3 md:grid-cols-2">
          {Object.entries(report.ablations).map(([key, outcome]) => <div className="rounded-md border border-slate-200 p-3 text-sm" key={key}>
            <h4 className="font-semibold capitalize">{label(key)}</h4>
            <p className="text-xs text-slate-600">{label(outcome.metric)}</p>
            {Object.entries(outcome.variants).map(([name, stat]) => <p className="mt-1" key={name}>
              {label(name)} · {stat.value == null ? t("No data") : Math.round(stat.value * 100) + "%"} ({stat.samples}){stat.mean_ms != null && " · " + Math.round(stat.mean_ms) + " ms"}
            </p>)}
          </div>)}
        </div>
        {report.trajectories > 0 && <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
          event.preventDefault();
          void act(async () => {
            await api(root + "/rollout", "POST", { eval_id: report.eval_id, profile, candidate: candidate.trim() || null, percentage: percent });
            setStatus("Classroom rollout saved");
          });
        }}>
          <label className="grid gap-1 text-sm">{t("Candidate deployment")}<input className={input} value={candidate} onChange={e => setCandidate(e.target.value)} /></label>
          <label className="grid gap-1 text-sm">{t("Policy")}<select className={input} value={profile} onChange={(event) => setProfile(event.target.value)}>
            <option value="adaptive">{t("Learner-aware")}</option><option value="history">{t("History-aware")}</option><option value="teacher_only">{t("Teacher only")}</option>
            <option value="reviewed_router">{locale === "zh-CN" ? "教师审阅样本路由" : "Reviewed classroom router"}</option>
          </select></label>
          <label className="grid gap-1 text-sm">{t("Rollout percentage")}<input type="number" className={input + " w-24"} min={0} max={100}
            value={percent} onChange={(event) => setPercent(event.target.valueAsNumber)} /></label>
          <button className={button} disabled={busy}>{t("Save rollout")}</button>
        </form>}
      </div>}
    </Details>

    <Details title={t("Operations dashboard")}>
      <button className={button} disabled={busy} onClick={() => void act(async () => setOps(await api<Operations>("/ops/overview")))}>{t("Load provider and run metrics")}</button>
      {ops && <OperationsMetrics metrics={ops} />}
    </Details>
  </section>;
}
