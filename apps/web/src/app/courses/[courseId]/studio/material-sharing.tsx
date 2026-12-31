import { useEffect, useState } from "react";
import { useLanguage } from "@/app/language";
import { api, request } from "@/lib/studio-api";
import { Feedback } from "@/lib/ui";

type Recipient = { id: string; email: string };
type Sharing = { public: boolean; recipients: Recipient[] };

export function MaterialSharing({ id }: { id: string }) {
  const { t, errorText } = useLanguage();
  const path = "/materials/" + id + "/sharing";
  const [open, setOpen] = useState(false);
  const [sharing, setSharing] = useState<Sharing>();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!open) return;
    let current = true;
    void api<Sharing>(path).then(result => { if (current) setSharing(result); })
      .catch((failure: Error) => { if (current) setError(failure.message); });
    return () => { current = false; };
  }, [path, open, attempt]);

  async function update(work: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await work();
      setSharing(await api<Sharing>(path));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={event => setOpen(event.currentTarget.open)} className="rounded-lg border border-slate-200 p-2.5 text-sm">
    <summary className="cursor-pointer font-medium">{t("Share material")}</summary>
    <div className="mt-3 grid gap-2">
      {error && <Feedback state="error" title={errorText(error)}
        action={<button className="ea-button" onClick={() => { setError(""); setAttempt(value => value + 1); }}>{t("Retry")}</button>} />}
      {!sharing && !error && <Feedback state="loading" title={t("Working…")} />}
      {sharing && <>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={sharing.public} disabled={busy}
            onChange={event => void update(() => api(path, "PUT", { public: event.target.checked }))} />
          {t("Public material")}
        </label>
        <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
          event.preventDefault();
          void update(async () => { await api(path, "POST", { email: email.trim() }); setEmail(""); });
        }}>
          <label className="ea-field min-w-0 flex-1">{t("Share with account")}
            <input className="ea-input" type="email" required value={email} onChange={event => setEmail(event.target.value)} />
          </label>
          <button className="ea-button" disabled={busy || !email.trim()}>{t("Share material")}</button>
        </form>
        {sharing.recipients.map(recipient => <div className="flex flex-wrap items-center justify-between gap-2" key={recipient.id}>
          <span>{recipient.email}</span>
          <button className="ea-button ea-button--small" disabled={busy} onClick={() => void update(async () => {
            const response = await request(path + "/" + recipient.id, "DELETE");
            if (!response.ok) throw new Error("Unable to revoke access");
          })}>{t("Revoke access")}</button>
        </div>)}
      </>}
    </div>
  </details>;
}
