import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/studio-api";
import { useLanguage } from "@/app/language";

type Card = { id: string; delayed?:boolean; diagnosis?: string; correction?: string; question: string; options: string[];
  correct: boolean | null; choice: number | null; correct_option?: number; explanation?: string };
type Report = {
  notes: { version:string; version_no:number; course: string; body: string }[];
  errors: { delay_ready:boolean; id: string; title: string; date: string; question: string; answer: string; card?: Card }[];
  phases: Record<string, { passed: number; total: number }>;
  concepts: { version?:string; scene?:string; course: string; title: string; mastery: number; attempts: number; due: string; days: number }[];
};

export function StudyCenter({ tab, version }: { tab:string; version?:string|null }) {
  const { t, locale } = useLanguage();
  const [report, setReport] = useState<Report>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(true);
  useEffect(() => {
    if (!open) return;
    const ctrl = new AbortController();
    void api<Report>("/study/report", "GET", undefined, { signal: ctrl.signal })
      .then(setReport).catch(err => { if (!ctrl.signal.aborted) setError(err.message); });
    return () => ctrl.abort();
  }, [open]);
  async function update(url: string, data?: unknown) {
    setBusy(true);
    setError("");
    try {
      await api(url, "POST", data);
      setReport(await api<Report>("/study/report"));
    } catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }
  const concepts = report?.concepts.filter(item=>!version || item.version===version) ?? [];
  if (tab==="review") concepts.sort((a,b)=>a.days-b.days || a.mastery-b.mastery);
  else concepts.sort((a,b)=>a.mastery-b.mastery);
  return <details open={open} className="ea-panel ea-panel-body min-w-0 space-y-3 text-sm" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary className="cursor-pointer text-base font-semibold">{t(tab==="notes"?"My notes":tab==="errors"?"Mistake notebook":tab==="review"?"Review schedule":"Study report")}</summary>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    {open && !report && !error && <p>{t("Loading…")}</p>}
    {report && <>
      {(tab==="report" && !version) && <div className="flex flex-wrap gap-2">
        {Object.entries(report.phases).map(([phase, count]) => <span className="rounded-lg bg-indigo-50 px-3 py-2 text-indigo-950" key={phase}>
          {phase==="delayed"?(locale==="zh-CN"?"延迟复测":"Delayed check"):t(phase)} · {count.passed} / {count.total} {t("passed")}
        </span>)}
      </div>}
      {(tab==="report"||tab==="review") && <>
      {tab==="report" && <div className="row"><h3 className="font-semibold">{t("Estimated mastery")}</h3>
        <Link className="ea-link" href={"/profile?tab=review"+(version?"&version="+version:"")}>{t("Review schedule")} →</Link></div>}
      {concepts.length === 0 && <p>{t("Complete a quiz or practice to see your progress.")}</p>}
      {concepts.map((item, i) => <div key={i} className="border-l-2 border-teal-500 pl-3">
        <p className="text-xs text-slate-500">{item.course}</p>
        <div className="row"><p className="font-medium">{item.title}</p>
          {tab && item.scene && <Link className="ea-link" href={"/learn?version="+item.version+"&scene="+item.scene}>{t("Review lesson")} →</Link>}
        </div>
        <progress value={item.mastery} className="h-1 w-full accent-teal-600" />
        <p>{t("Estimated mastery")} {Math.round(item.mastery * 100)}% · {item.attempts} {t("attempts")} · {item.days <= 0 ? t("Review today") : item.due}</p>
      </div>)}
      </>}
      {tab==="errors" && <>
      <h3 className="font-semibold">{t("Mistake notebook")} · {report.errors.length}</h3>
      {report.errors.map(({ id, date, title, question, answer, card, delay_ready }) => <details key={id} className="space-y-2 rounded-lg border border-slate-200 p-3">
        <summary className="cursor-pointer">{card?.correct && "✓ "}{title} · {date}</summary>
        <p>{question}</p>
        <p className="text-slate-600">{t("Your answer")} · {answer}</p>
        {card && <div className="space-y-2">
          {card.delayed && <strong className="text-teal-800">{locale==="zh-CN"?"延迟复测 · 独立作答后查看解析":"Delayed check · Feedback after submission"}</strong>}
          {card.diagnosis && <><p className="rounded-lg bg-amber-50 p-3">{card.diagnosis}</p><p>{card.correction}</p></>}
          <h4 className="font-semibold">{card.question}</h4>
          {card.options.map((option, index) => <button className={"block w-full rounded-lg border p-3 text-left " +
            (card.correct_option === index ? "bg-teal-50" : card.choice === index ? "bg-red-50" : "bg-white")} key={index}
            disabled={busy || card.choice !== null} onClick={() => void update("/study/practice/" + card.id + "?choice=" + index)}>
            {card.choice === index && "● "}{option}</button>)}
          {card.choice !== null && <p>{t(card.correct ? "Correct" : "Incorrect")} · {card.explanation}</p>}
        </div>}
        {delay_ready && (!card || card.choice!==null) && <button className="ea-button ea-button--primary" disabled={busy}
          onClick={()=>void update("/study/errors/"+id+"/practice?locale="+locale+"&delayed=true")}>
          {locale==="zh-CN"?"开始延迟复测 · 已满 24 小时":"Delayed check · After 24 h"}</button>}
        {(!card || card.choice !== null) && <button className="ea-button" disabled={busy}
          onClick={() => void update("/study/errors/" + id + "/practice?locale=" + locale)}>
          {t(busy ? "Preparing…" : "Explain and give me a new question")}</button>}
      </details>)}
      </>}
      {tab==="notes" && <>
      <h3 className="font-semibold">{t("Saved notes")} · {report.notes.filter(n=>!version||n.version===version).length}</h3>
      {report.notes.filter(n=>!version||n.version===version).map(note => <details key={note.version} className="note-card">
        <summary>{note.course} · {t("Version {version}",{version:note.version_no})}</summary>
        <p className="whitespace-pre-wrap">{note.body}</p>
        <Link className="ea-link" href={"/learn?version="+note.version}>{t("Open lesson")} →</Link>
      </details>)}
      </>}
    </>}
  </details>;
}

type Metrics = {
  trials:{model:string;condition:string;accuracy:number;sd:number;samples:number;repeats:number;batch_ms:number;failures:number}[];
  learning:{cohort:string;n:number;mean_score:number;gain:number|null;pairs:number}[];
  layout:{title:string;score:number;issues:{issue:string}[]}[];
  turns: { id: string; status: string; question: string; speaker: string; skills: string[]; reason: string;
    checks:{phase:string;score:number;scripted:boolean}[];teaching?:{strategy:string;steps:{kind:string;speaker:string}[]};signal?:string;role_context:Record<string,number>;
    recall_count:number; adjustment:string; at:string; timeline:{node:string;kind:string;at:string}[]; elapsed: number; first: number; usage: { tokens: number }; limit: number; steps: string[];
    calls: { at:string; service:string; type:string; operation: string; source?: string; model?: string; tokens?: number; ms: number; status: string }[] }[];
  success: number; p95?: number;
  performance?:Record<"elapsed_ms"|"first_ms"|"tokens"|"cost",{n:number;p50:number|null;p95:number|null}>;
  comparison: { model:string; cases:{correct:boolean;ms:number;tokens:number;cost:number|null}[] }[];
  benchmark?: { model: string; documents: number;
    lesson_page_mrr: Record<string,number>;
    paired:Record<string,{improved:number;declined:number}>;
    retrieval: Record<string, { samples: number; recall5: number; mrr: number; ndcg5: number }>;
    routing: Record<string, { hits: number; samples: number }> };
};

export function RunPanel({ trace }: { trace?: string }) {
  const { t,locale } = useLanguage();
  const [data, setData] = useState<Metrics>();
  const [error, setError] = useState("");
  useEffect(()=>{
    api<Metrics>("/study/metrics"+(trace?"?trace_id="+trace:"")).then(setData).catch(e=>setError(e.message));
  },[trace]);
  if(!data)return <p role="status">{error||t("Loading…")}</p>;
  return <section className="run-panel">
    {!trace && data.performance && <div className="metrics">
      {(["first_ms","elapsed_ms","tokens","cost"] as const).map((key,i)=>{
        const value=data.performance![key];
        return <article key={key}><small>{locale==="zh-CN"?["首句 ms","整轮 ms","Token","有标价的成本"][i]:key} · n={value.n}</small>
          <strong>{value.p50??"—"} / {value.p95??"—"}</strong><small>P50 / P95</small></article>
      })}
    </div>}
    {!trace && <div className="metrics">
      <article><small>{t("Latest turns")}</small><strong>{data.turns.length}</strong></article>
      <article><small>{t("Successful runs")}</small><strong>{data.success}</strong></article>
      <article><small>P95</small><strong>{data.p95??"—"} ms</strong></article>
      <article><small>Tokens</small><strong>{data.turns.reduce((sum,r)=>sum+(r.usage.tokens??0),0).toLocaleString()}</strong></article>
    </div>}
    {!trace && <>
      <div className="ea-panel ea-panel-body space-y-3 overflow-x-auto">
        <h3 className="font-semibold">{t("Retest and transfer")}</h3>
        <table className="w-full text-left tabular-nums whitespace-nowrap">
          <thead><tr>{["Prior activity","Attempts","Mean score","Pairs","Paired gain"].map(v=><th key={v}>{t(v)}</th>)}</tr></thead>
          <tbody>{Object.entries({matched:"With memory",unmatched:"Without matches",practice:"Exercise review"}).map(([key,label])=>{
            const row=data.learning.find(x=>x.cohort===key);
            return <tr key={key} className="border-t border-slate-200"><td className="py-2 pr-4">{t(label)}</td>
              <td>{row?.n??0}</td><td>{row?(row.mean_score*100).toFixed(1)+"%":"—"}</td><td>{row?.pairs??0}</td>
              <td>{row?.gain==null?"—":(row.gain*100).toFixed(1)+" pp"}</td></tr>
          })}</tbody>
        </table>
        <small>{t("Same session and concept. Observational differences cannot establish a causal effect.")}</small>
      </div>
      {!!data.trials.length && <div className="ea-panel ea-panel-body space-y-3 overflow-x-auto">
        <h3 className="font-semibold">{t("Repeated model trials")}</h3>
        <table className="w-full text-left tabular-nums whitespace-nowrap">
          <thead><tr>{["Condition","Model","Questions × rounds","Accuracy","Round SD","Batch latency","Failed batches"].map(v=><th className="pr-4" key={v}>{t(v)}</th>)}</tr></thead>
          <tbody>{data.trials.map(row=><tr key={row.model+row.condition} className="border-t border-slate-200">
            <td className="py-2 pr-4">{t(row.condition==="numeric"?"Numeric":row.condition==="grounded"?"With evidence":"Evidence removed")}</td>
            <td className="pr-4">{row.model}</td><td>{row.samples} × {row.repeats}</td><td>{(row.accuracy*100).toFixed(1)}%</td>
            <td>{(row.sd*100).toFixed(1)} pp</td><td>{row.batch_ms} ms</td><td>{row.failures}</td>
          </tr>)}</tbody>
        </table>
        <small>{t("Shuffled question order. Unanswered items score zero. Evidence conditions use the same questions.")}</small>
      </div>}
      {!!data.layout.length && <details className="ea-panel ea-panel-body">
        <summary className="cursor-pointer font-semibold">{t("Layout checks")} · {data.layout.length} {t("Slides")} · {t("Flagged")} {data.layout.filter(x=>x.issues.length).length}</summary>
        {data.layout.map((page,i)=><div className="row py-2" key={i}><span>{page.title}</span>
          <small>{[...new Set(page.issues.map(x=>t(x.issue)))].join(" · ")} {page.score}/100</small></div>)}
      </details>}
    </>}
      {!trace && data.benchmark && <div className="ea-panel ea-panel-body space-y-3 overflow-x-auto">
        <h3 className="font-semibold">{t("Fixed bilingual benchmark")} · {data.benchmark.model} · {data.benchmark.documents} {t("documents")}</h3>
        <table className="w-full text-left tabular-nums"><thead><tr><th>{t("Retrieval")}</th><th>n</th><th>Recall@5</th><th>MRR</th><th>NDCG@5</th><th>{t("Lesson page MRR")}</th></tr></thead>
          <tbody>{Object.entries(data.benchmark.retrieval).map(([name, item]) => <tr key={name} className="border-t border-slate-200">
            <td className="py-2">{name}</td><td>{item.samples}</td><td>{item.recall5}</td><td>{item.mrr}</td><td>{item.ndcg5}</td><td>{data.benchmark?.lesson_page_mrr[name]}</td></tr>)}</tbody></table>
        <div className="flex flex-wrap gap-3 text-sm">
          {Object.entries(data.benchmark.paired).map(([mode,r])=>
            <span key={mode} className="rounded-lg bg-emerald-50 px-3 py-2">
              {t("Reranked vs")} {mode} · ↑ {r.improved} · ↓ {r.declined}
            </span>)}
        </div>
        <small>{t("Arrows count queries with better or worse target rank. Course results use exported pages and manual labels.")}</small>
        <p>{t("Speaker selection")} · {Object.entries(data.benchmark.routing).map(([name, item]) => name + " " + item.hits + "/" + item.samples).join(" · ")}</p>
      </div>}
    {!trace && !!data.comparison?.length && <div className="ea-panel ea-panel-body space-y-2 overflow-x-auto">
      <h3 className="font-semibold">{t("Model comparison")}</h3>
      <table className="w-full text-left tabular-nums whitespace-nowrap"><thead><tr><th>{t("Model")}</th><th>{t("Correct answers")}</th>
        <th>{t("Average latency")}</th><th>Tokens</th><th>{t("Estimated cost")}</th></tr></thead>
        <tbody>{data.comparison.map(({model,cases})=><tr key={model} className="border-t border-slate-200">
          <td className="py-2 pr-4">{model}</td><td>{cases.filter(c=>c.correct).length} / {cases.length}</td>
          <td>{Math.round(cases.reduce((v,c)=>v+c.ms,0)/cases.length)} ms</td><td>{cases.reduce((v,c)=>v+c.tokens,0)}</td>
          <td>{cases.every(c=>c.cost!=null)?cases.reduce((v,c)=>v+(c.cost??0),0).toFixed(5):"—"}</td>
        </tr>)}</tbody>
      </table>
      <small>{t("Fixed short questions on RGB, math, code and bit depth. These results do not measure teaching quality.")}</small>
    </div>}
    {data.turns.length===0 && <p>{t("No recorded runs")}</p>}
    {data.turns.map(run=><details key={run.id} open={!!trace} className="ea-panel ea-panel-body trace-entry">
      <summary><span className="ea-pill" data-tone={run.status==="success"?"success":"warning"}>{run.status}</span> {run.question}</summary>
      <div className="trace-facts">
        <small>{new Date(run.at).toLocaleString()} · {run.id}</small>
        <p>{t("Speaker")} · {run.speaker??"—"} {run.reason}</p>
        {run.teaching&&<div className="rounded-lg bg-emerald-50 p-3 text-sm">
          <strong>{run.signal} → {run.teaching.strategy}</strong>
          {run.checks.map((c,i)=><span className="ml-2 ea-pill" key={i}>
            {c.scripted&&(locale==="zh-CN"?"脚本验证 · ":"Scripted · ")}
            {locale==="zh-CN"?(c.phase==="retest"?"复测":"迁移"):c.phase} {Math.round(c.score*100)}%
          </span>)}
          <p>{run.teaching.steps.map(s=>s.speaker+" · "+s.kind).join(" → ")}</p>
          {Object.entries(run.role_context).map(([key,n])=><small key={key}>{key} · {t("Learning context matches")} {n} </small>)}
        </div>}
        <p>{t("Latency")} {run.elapsed??"—"} ms · {t("First sentence")} {run.first??"—"} ms · {run.usage.tokens??0} / {run.limit} tokens</p>
        <div className="skill-tags">{run.skills.map(skill=><span key={skill}>Skill · {skill}</span>)}</div>
        {!!run.recall_count && <div className="rounded-lg bg-emerald-50 p-3">
          <strong>{t("Learning context matches")} · {run.recall_count}</strong>
          <p>{t(run.adjustment)}</p></div>}
        <ol className="trace-steps">
          {[...run.timeline.map(step=>({at:step.at,title:step.node,detail:step.kind})),
            ...run.calls.map(c=>({at:c.at,title:c.operation,detail:[c.type,c.service,c.source,c.model,c.status,c.ms!=null?c.ms+" ms":"",c.tokens?c.tokens+" tokens":""].filter(Boolean).join(" · ")}))]
            .sort((a,b)=>Date.parse(a.at)-Date.parse(b.at)).map((step,i)=><li key={i}>
              <time>+{Date.parse(step.at)-Date.parse(run.at)} ms</time><div><strong>{step.title}</strong><p>{step.detail}</p></div>
            </li>)}
        </ol>
      </div>
    </details>)}
  </section>;
}
