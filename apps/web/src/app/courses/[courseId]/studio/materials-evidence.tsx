import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { useLanguage } from "@/app/language";
import { listChunks, searchKnowledge } from "@/lib/eduagent-api";
import type { Material, MaterialChunk, SearchResult } from "@/lib/eduagent-api";
import { Feedback, PanelHeading } from "@/lib/ui";

export type EvidenceSelection = { material: Material; chunkId?: string };

export function EvidencePreview({ selection }: { selection?: EvidenceSelection }) {
  const { t, errorText } = useLanguage();
  const [chunks, setChunks] = useState<MaterialChunk[]>();
  const [page, setPage] = useState("");
  const [failure, setFailure] = useState("");
  const [attempt, setAttempt] = useState(0);
  const id = selection?.material.id;
  const selected = selection?.chunkId;

  useEffect(() => {
    if (!id) return;
    let active = true;
    void listChunks(id).then(items => {
      if (active) setChunks(items);
    }).catch((error: Error) => {
      if (active) setFailure(error.message);
    });
    return () => { active = false; };
  }, [id, attempt]);

  const pages = [...new Set(chunks?.flatMap(chunk => chunk.page_no == null ? [] : [chunk.page_no]))].sort((a, b) => a - b);
  const allVisible = chunks?.filter(chunk => !page || String(chunk.page_no) === page) ?? [];
  const focused = allVisible.find(chunk => chunk.id === selected);
  const visible = focused ? [focused, ...allVisible.filter(chunk => chunk.id !== focused.id)] : allVisible;

  return <section id="material-evidence" className="ea-panel ea-panel-body space-y-3">
    <PanelHeading title={t("Chunk / Evidence Preview")} description={selection?.material.original_filename}
      actions={pages.length > 0 && <select className="ea-input !w-auto" aria-label={t("Filter by page")} value={page}
        onChange={event => setPage(event.target.value)}>
        <option value="">{t("All pages")}</option>
        {pages.map(number => <option value={number} key={number}>{t("Page {page}", { page: number })}</option>)}
      </select>} />
    {!selection ? <Feedback state="empty" title={t("Select a ready material.")} /> :
      failure ? <Feedback state="error" title={t("Failed to load chunks")} detail={errorText(failure)}
        action={<button type="button" className="ea-button" onClick={() => { setFailure(""); setAttempt(value => value + 1); }}>{t("Retry")}</button>} /> :
      !chunks ? <Feedback state="loading" title={t("Loading chunks...")} /> :
      !visible.length ? <Feedback state="empty" title={t("No chunks found.")} /> :
      <ul className="max-h-[33rem] space-y-2 overflow-y-auto">
        {visible.map(chunk => <li key={chunk.id}
          className={"rounded-lg border p-3 " + (selected === chunk.id ? "border-blue-300 bg-blue-50" : "border-slate-200")}>
          <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-600">
            <span>{t("Chunk #")}{chunk.chunk_index}</span>
            {chunk.page_no != null && <span>{t("Page {page}", { page: chunk.page_no })}</span>}
            {chunk.section && <span>{chunk.section}</span>}
            <span>{t("Tokens≈")} {chunk.token_count}</span>
          </div>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-relaxed">{chunk.text || t("No chunk text.")}</p>
        </li>)}
      </ul>}
  </section>;
}

function metric(value: number | null, digits?: number) {
  return value == null ? "—" : digits === undefined ? String(value) : Number(value).toFixed(digits);
}

export function RagDebug({ courseId, materials, onSelect }: {
  courseId: string;
  materials: Material[];
  onSelect: (selection: EvidenceSelection) => void;
}) {
  const { t, errorText } = useLanguage();
  const [query, setQuery] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [failure, setFailure] = useState("");

  async function search(text: string) {
    setSearching(true);
    setFailure("");
    setSubmitted(text);
    setResults([]);
    try { setResults(await searchKnowledge(courseId, text, 5)); }
    catch (error) { setFailure(error instanceof Error ? error.message : String(error)); }
    finally { setSearching(false); }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (query.trim()) void search(query.trim());
  }

  return <section className="ea-panel ea-panel-body space-y-4">
    <PanelHeading title={t("Retrieval + Rerank Debug")} description={t("Search indexed course material and inspect the evidence returned by retrieval.")} />
    <form className="flex flex-wrap gap-2" onSubmit={submit}>
      <input aria-label={t("Retrieval query")} className="ea-input !w-auto min-w-48 flex-1" value={query}
        onChange={event => setQuery(event.target.value)} placeholder={t("Ask a question about course materials...")} />
      <button type="submit" className="ea-button ea-button--primary" disabled={searching || !query.trim()}>
        {t(searching ? "Searching..." : "Search")}
      </button>
    </form>
    {searching ? <Feedback state="loading" title={t("Searching...")} /> :
      failure ? <Feedback state="error" title={t("Search failed")} detail={errorText(failure)}
        action={<button className="ea-button" type="button" onClick={() => void search(submitted)}>{t("Retry")}</button>} /> :
      submitted && !results.length ? <Feedback state="empty" title={t("No matching evidence")} detail={t("Try a more specific query or process additional course materials.")} /> :
      !submitted && <Feedback state="empty" title={t("Enter a retrieval query to inspect evidence.")} />}
    {!!results.length && <ol className="space-y-3">
      {results.map((result, index) => {
        const source = materials.find(material => material.id === result.material_id);
        const scores = [
          ["Vector rank", metric(result.retrieval_rank)], ["Vector score", metric(result.retrieval_score ?? result.similarity, 4)],
          ["Distance", metric(result.distance, 4)], ["Rerank rank", metric(result.rerank_rank)], ["Rerank score", metric(result.rerank_score, 4)],
        ];
        return <li key={result.evidence_id} className="rounded-xl border border-slate-200 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0 break-words text-sm">
              <span className="ea-mono mr-2 text-xs text-slate-500">#{index + 1}</span><strong>{source?.original_filename ?? t("Course source")}</strong>
              {result.page_no != null && <span className="ml-2 text-xs text-slate-600">{t("Page {page}", { page: result.page_no })}</span>}
              {result.section && <p className="mt-1 text-xs text-slate-600">{result.section}</p>}
            </div>
            {source && <button className="ea-button ea-button--small" type="button"
              onClick={() => onSelect({ material: source, chunkId: result.chunk_id })}>{t("View source chunk")}</button>}
          </div>
          <p className="my-3 whitespace-pre-wrap break-words text-sm leading-relaxed">{result.text || t("No result text.")}</p>
          <dl className="material-debug-metrics">
            {scores.map(([name, value]) => <div key={name}><dt>{t(name)}</dt><dd className="ea-mono">{value}</dd></div>)}
          </dl>
          <details className="mt-3 text-xs text-slate-600">
            <summary className="cursor-pointer font-medium">{t("Evidence details")}</summary>
            <dl className="mt-2 space-y-1 break-all">
              <div><dt className="inline">{t("Evidence:")} </dt><dd className="ea-mono inline">{result.evidence_id}</dd></div>
              <div><dt className="inline">{t("Chunk:")} </dt><dd className="ea-mono inline">{result.chunk_id}</dd></div>
            </dl>
            {Object.keys(result.locator ?? {}).length > 0 && <pre className="ea-mono mt-2 max-h-40 overflow-auto rounded-lg bg-slate-50 p-2">{JSON.stringify(result.locator, null, 2)}</pre>}
          </details>
        </li>;
      })}
    </ol>}
  </section>;
}
