"use client";

import { useRouter } from "next/navigation";
import { useLanguage } from "./language";

type HistoryEntry = { index: number; url: string | null };
type BrowserNavigation = { currentEntry: HistoryEntry; entries(): HistoryEntry[] };

export function useBack(fallback = "/courses") {
  const router = useRouter();
  return () => {
    // Skip anchor jumps inside the studio. A shared link may have no prior app entry.
    const nav = (window as Window & { navigation?: BrowserNavigation }).navigation;
    if (nav) {
      const current = nav.currentEntry.index;
      const entries = nav.entries();
      for (let i = current - 1; i >= 0; i--) {
        const entry = entries[i].url;
        if (!entry) break;
        const previous = new URL(entry);
        if (previous.origin !== location.origin) break;
        if (previous.pathname === location.pathname && previous.search === location.search) continue;
        if (previous.hash === "#new-course") break;
        window.history.go(i - current);
        return;
      }
    }
    router.replace(fallback);
  };
}

export function BackButton({ onBack, label, disabled, fallback }: {
  onBack?: () => void; label?: string; disabled?: boolean; fallback?: string;
}) {
  const { t } = useLanguage();
  const back = useBack(fallback);
  return <button type="button" className="ea-button ea-back" disabled={disabled}
    aria-label={label ?? t("Back")} onClick={onBack ?? back}>
    <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M20 12H4m7-7-7 7 7 7"/></svg>
  </button>;
}

export function refineView(fields: Record<string, string>) {
  const url = new URL(location.href);
  for (const [key,value] of Object.entries(fields)) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  window.history.replaceState(null, "", url);
}
