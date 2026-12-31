import type { SaveDraft } from "./use-draft";
import { useEffect, useImperativeHandle, useRef, useState } from "react";
import { useLanguage } from "@/app/language";
import { ProjectWorkspace } from "./project-workspace";
import type { LectureLoad } from "./lecture-player";

export type Channels = { red: number; green: number; blue: number };
const yellow: Channels = { red: 255, green: 255, blue: 0 };
const channels = ["red", "green", "blue"] as const;
const captions = { red: "Red", green: "Green", blue: "Blue" };
const control = "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium disabled:opacity-45";

export function RgbLab({ initial, busy, submit, ask, update }: {
  initial?: Channels; busy: boolean; update?: (value: Channels) => void; submit: (value: Channels) => void; ask?: (value: Channels) => void;
}) {
  const { t } = useLanguage();
  const [value, setValue] = useState(initial ?? yellow);
  const rgb = channels.map((channel) => value[channel]).join(", ");
  return <section className="space-y-4 rounded-xl border border-slate-200 p-4" aria-label={t("RGB mixing lab")}>
    <p className="text-sm">{t("Adjust yellow to the target orange RGB (255, 165, 0).")}</p>
    <div className="h-24 rounded-lg border border-slate-300" role="img" aria-label={"RGB (" + rgb + ")"}
      style={{ backgroundColor: "rgb(" + rgb + ")" }} />
    <output className="font-mono text-sm">RGB ({rgb})</output>
    {channels.map((channel) => <label key={channel} className="grid grid-cols-[5rem_1fr_2rem] items-center gap-3 text-sm">
      {t(captions[channel])}
      <input type="range" min={0} max={255} value={value[channel]} onChange={(event) => {
        const next = { ...value, [channel]: event.target.valueAsNumber };
        setValue(next);
        update?.(next);
      }} />
      {value[channel]}
    </label>)}
    <div className="flex flex-wrap gap-2">
      <button className={control} type="button" disabled={busy} onClick={() => submit(value)}>{t("Submit experiment")}</button>
      {ask && <button className={control} type="button" disabled={busy} onClick={() => ask(value)}>{t("Ask about these channel values")}</button>}
    </div>
  </section>;
}

type RgbCheck = { input: number[]; actual: number[]; expected: number[]; passed: boolean };
type RgbReport = { attempt: string; milestone: string; passed: boolean; errors: string[]; channels: Channels; checks?: RgbCheck[] };
type Draft = { channels: Channels; rationale: string; rule: Channels };
type Progress = {
  state: { status: string; position: { milestoneId?: string } }; reports?: RgbReport[]; draft?: Partial<Draft>;
};
const zero = { red: 0, green: 0, blue: 0 };
const rgbText = (values: number[]) => "RGB (" + values.join(", ") + ")";

export function RgbProject({ url, load, ask, save }: { save: SaveDraft; url: string; load: LectureLoad; ask: (message: string) => void }) {
  const { t, errorText, locale } = useLanguage();
  const [progress, setProgress] = useState<Progress>();
  const [draft, setDraft] = useState<Draft>({ channels: yellow, rationale: "", rule: zero });
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [dirty, setDirty] = useState(false);
  const saveFiles = useRef<() => Promise<void>>(null);
  function edit(next: Draft) {
    setDraft(next);
    setDirty(true);
    setSaved(false);
  }
  const [error, setError] = useState("");
  useEffect(() => {
    void load(url).then((response) => response.json()).then((value: Progress) => {
      setProgress(value);
      setDraft({ channels: value.draft?.channels ?? yellow, rationale: value.draft?.rationale ?? "",
        rule: value.draft?.rule ?? zero });
    }).catch((err: Error) => setError(err.message));
  }, [url, load]);
  async function request(changes: Draft, mode: "draft" | "submit") {
    setBusy(true);
    setSaved(false);
    setError("");
    try {
      if (mode === "draft") {
        await load(url, changes, { method: "PATCH" });
        setDirty(false);
        setSaved(true);
      } else {
        const response = await load(url, { ...changes, attempt: crypto.randomUUID() });
        setProgress(await response.json());
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const milestone = progress?.state.position.milestoneId;
  const completed = progress?.state.status === "completed";
  useImperativeHandle(save, () => async () => {
    if (busy) throw new Error(locale === "zh-CN" ? "请等待项目操作完成后再离开。" : "Wait for the project operation to finish.");
    if (milestone === "plan" && dirty && !completed) await load(url, draft, { method: "PATCH" });
    else await saveFiles.current?.();
  });
  return <section className="space-y-4" aria-label={t("RGB mixing project")}>
    <ol className="flex gap-3">{["plan","build"].map((id,i)=>
      <li key={id} aria-current={milestone===id?"step":undefined} className="ea-pill aria-[current=step]:bg-emerald-100">
        {i+1} · {t(i?"Build and test the result":"Plan the channel change")}</li>)}</ol>
    {error && <p role="alert" className="text-sm text-rose-800">{errorText(error)}</p>}
    {progress && milestone === "plan" && !completed && <>
      <h4 className="font-semibold">{t("Plan the channel change")}</h4>
      <label className="block space-y-1 text-sm">{t("Explain your channel changes")}
        <textarea className="block w-full rounded-md border border-slate-300 p-2" maxLength={3000}
          value={draft.rationale} disabled={busy} onChange={(event) => edit({ ...draft, rationale: event.target.value })} />
      </label>
      <RgbLab initial={draft.channels} busy={busy || !draft.rationale.trim()}
        update={(value) => edit({ ...draft, channels: value })}
        submit={(value) => void request({ ...draft, channels: value }, "submit")} />
      <button type="button" className={control} disabled={busy} onClick={() => ask(
        (locale === "zh-CN"
          ? "作为项目导师，帮我分析现在的通道计划，给一个提示，必要时用讲解板。"
          : "Act as my project mentor. Give a hint about my channel plan and use the explanation board if helpful.")
        + "\n" + rgbText(channels.map(channel => draft.channels[channel])) + "\n" + draft.rationale.slice(0, 650),
      )}>{t("Ask for project help")}</button>
      <button type="button" className={control} disabled={busy} onClick={() => void request(draft, "draft")}>{t("Save project draft")}</button>
      {saved && <p role="status" className="text-sm">{t("Project draft saved")}</p>}
    </>}
    {progress && (milestone === "build" || completed) &&
      <ProjectWorkspace save={saveFiles} path={url.replace(/\/rgb$/, "/workspace")} load={load} ask={ask} />}
    <ol className="space-y-2 text-sm" aria-live="polite">
      {progress?.reports?.map((item) => <li className="rounded-md bg-slate-50 p-2" key={item.attempt}>
        <p>{t(item.milestone === "plan" ? "Plan the channel change" : "Build and test the result")} ·
          {" " + rgbText(channels.map((channel) => item.channels[channel])) + " · "}
          {t(item.passed ? "Passed" : "Revise these inputs")}</p>
        {!item.passed && <p>{item.errors.map((name) => t(name === "rule" ? "RGB adjustment rule" :
          captions[name as keyof Channels] ?? "Explain your channel changes")).join(", ")}</p>}
        {!!item.checks?.length && <ul className="mt-2 space-y-1 font-mono text-xs">
          {item.checks.map((check) => <li key={check.input.join(",")}>
            {rgbText(check.input)} → {rgbText(check.actual)} · {t(check.passed ? "Passed" : "Try again")}
            {!check.passed && " (" + t("Expected") + " " + rgbText(check.expected) + ")"}
          </li>)}
        </ul>}
      </li>)}
    </ol>
  </section>;
}
