"use client";

import { useSyncExternalStore } from "react";
import { localeFromCookie, readLocale, translate } from "../../../../packages/shared-types/src/language";
import { LanguageProvider } from "./language";
import { PageFallback } from "./page-fallback";
import "../../../../packages/ui/src/tokens.css";
import "./globals.css";

const title = "EduAgent Course Workspace";
const subscribe = () => () => {};
const browserLocale = () => localeFromCookie(document.cookie);
const serverLocale = () => readLocale();

export default function GlobalError() {
  const locale = useSyncExternalStore(subscribe, browserLocale, serverLocale);
  return (
    <html lang={locale}>
      <head><title>{translate(locale, title)}</title></head>
      <body className="flex min-h-screen flex-col">
        <LanguageProvider key={locale} initialLocale={locale} title={title}>
          <PageFallback kind="error" />
        </LanguageProvider>
      </body>
    </html>
  );
}
