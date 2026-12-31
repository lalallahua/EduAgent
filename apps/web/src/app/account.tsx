"use client";

import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ProfileProvider, Avatar, type Identity as Profile } from "./preferences";
import { Feedback } from "@/lib/ui";
import { Arrow, SproutBot, Wordmark } from "./illustrations";
import { LanguagePicker, useLanguage } from "./language";

const api = "/api/eduagent";
type Mode = "login" | "register";

export function AccountGate({ children }: { children: ReactNode }) {
  const { t } = useLanguage();
  const pathname = usePathname();
  const [menu, setMenu] = useState(false);
  const [profile, setProfile] = useState<Profile | null>();
  const [mode, setMode] = useState<Mode>("login");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [reveal, setReveal] = useState(false);
  const creating = mode === "register";
  useEffect(() => {
    const controller = new AbortController();
    void fetch(api + "/account/me", { cache: "no-store", signal: controller.signal })
      .then(async response => {
        if (response.status === 401) { setProfile(null); return; }
        if (!response.ok) throw new Error();
        setProfile(await response.json() as Profile);
      }).catch(() => { if (!controller.signal.aborted) setError("Account service unavailable"); });
    return () => controller.abort();
  }, [attempt]);

  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const response = await fetch(api + "/account/" + mode, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(form)),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Check your account details");
      setProfile(body as Profile);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Account service unavailable");
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(api + "/account/logout", { method: "POST" });
      if (!response.ok) throw new Error();
      setMode("login");
      setReveal(false);
      setMenu(false);
      setProfile(null);
    } catch {
      throw new Error("Could not sign out");
    } finally {
      setBusy(false);
    }
  }

  if (profile === undefined) return <main className="ea-page">
    {error ? <Feedback state="error" title={t(error)}
      action={<button className="ea-button" onClick={() => { setError(""); setAttempt(value => value + 1); }}>{t("Retry")}</button>} /> :
      <Feedback state="loading" title={t("Checking your account")} />}
  </main>;

  if (!profile) return <main className="auth-screen">
    <div className="auth-language"><LanguagePicker compact /></div>
    <section className="auth-card" aria-labelledby="auth-title">
      <SproutBot />
      <h1 id="auth-title"><Wordmark /></h1>
      <div className="auth-modes">
        {(["login", "register"] as const).map(value => (
          <button key={value} type="button" aria-pressed={mode === value} disabled={busy}
            onClick={() => {
              if (mode === value) return;
              setMode(value);
              setError("");
              setReveal(false);
            }}>{t(value === "login" ? "Sign in" : "Register")}</button>
        ))}
      </div>
      <form onSubmit={authenticate}>
        {creating && <label className="ea-field">{t("Display name")}
          <span className="auth-control">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 7 0 0 1 16 0"/></svg>
            <input className="ea-input" name="name" autoComplete="name" required maxLength={120} placeholder={t("Your name")} />
          </span>
        </label>}
        <label className="ea-field">{t("Email")}
          <span className="auth-control">
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4.5" width="19" height="15" rx="3"/><path d="m4 7 8 6 8-6"/></svg>
            <input className="ea-input" type="email" name="email" autoComplete="email" required maxLength={320}
              placeholder={t("Enter your email")} />
          </span>
        </label>
        <div className="ea-field">
          <label htmlFor="auth-password">{t("Password")}</label>
          <div className="auth-control">
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="10" width="16" height="11" rx="3"/><path d="M7 10V7a5 5 0 0 1 10 0v3M12 14v3"/></svg>
            <input key={mode} id="auth-password" className="ea-input" type={reveal ? "text" : "password"} name="password"
              placeholder={t(creating ? "At least 10 characters" : "Enter your password")}
              autoComplete={creating ? "new-password" : "current-password"} minLength={creating ? 10 : undefined}
              maxLength={128} required />
            <button type="button" className="auth-reveal" aria-label={t(reveal ? "Hide password" : "Show password")}
              onClick={() => setReveal(!reveal)}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M2 12Q12-3 22 12 12 27 2 12Z"/><circle cx="12" cy="12" r="3"/>
                {reveal && <path d="m3 3 18 18" />}
              </svg>
            </button>
          </div>
        </div>
        {creating && <p className="auth-note">{t("AI features send relevant material to model providers. Classroom conversations are kept for one year.")}</p>}
        {error && <p role="alert" className="auth-error">{t(error)}</p>}
        <button className="auth-submit" disabled={busy} type="submit">
          {busy && <span className="ea-spinner" aria-hidden="true" />}
          {t(creating ? "Create account" : "Sign in")}{!busy && <Arrow />}
        </button>
      </form>
    </section>
  </main>;

  return <ProfileProvider user={profile} updateUser={setProfile} signOut={signOut}>
    <header className="app-header">
      <div className="app-nav">
        <Link href="/" className="ea-brand"><Wordmark /></Link>
        <nav aria-label={t("Main navigation")}>
          <Link href="/" aria-current={pathname === "/" ? "page" : undefined}>{t("Home")}</Link>
          <Link href="/courses" aria-current={pathname.startsWith("/courses") ? "page" : undefined}>{t("My courses")}</Link>
          <Link href="/learn" aria-current={pathname === "/learn" ? "page" : undefined}>{t("Self-paced learning")}</Link>
          <Link href="/knowledge" aria-current={pathname === "/knowledge" ? "page" : undefined}>{t("Knowledge Q&A")}</Link>
        </nav>
        <div className="app-actions" onBlur={event=>{if (!event.currentTarget.contains(event.relatedTarget)) setMenu(false)}}
          onKeyDown={event=>{if (event.key==="Escape") setMenu(false)}}>
          <button type="button" className="account-trigger" aria-expanded={menu} aria-label={t("Account menu")} onClick={()=>setMenu(!menu)}>
            <Avatar user={profile}/>
          </button>
          {menu && <div className="account-menu">
          <Link href="/profile" onClick={()=>setMenu(false)}>{t("User center")}</Link>
          <Link href="/developer" onClick={()=>setMenu(false)}>{t("Developer center")}</Link>
          </div>}
        </div>
      </div>
    </header>
    {children}
  </ProfileProvider>;
}
