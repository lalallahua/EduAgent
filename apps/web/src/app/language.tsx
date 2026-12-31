"use client";

import { LanguageSelect } from "../../../../packages/ui/src/components";
import { useCallback, createContext, useContext, useState } from "react";
import type { ReactNode } from "react";
import { languageCookie, readLocale, translate, translateError, translateLabel } from "../../../../packages/shared-types/src/language";
import type { Locale } from "../../../../packages/shared-types/src/language";

function languageTools(locale: Locale) {
  return {
    locale,
    t: (message: string, values?: Record<string, string | number>) => translate(locale, message, values),
    label: (code: string) => translateLabel(locale, code),
    errorText: (error: string) => translateError(locale, error),
  };
}

type Language = ReturnType<typeof languageTools> & { changeLocale: (value: string) => void };
const LanguageContext = createContext<Language>({ ...languageTools(readLocale()), changeLocale() {} });

export function useLanguage() {
  return useContext(LanguageContext);
}

export function LanguagePicker({ compact = false }: { compact?: boolean }) {
  const { locale, t, changeLocale } = useLanguage();
  return <LanguageSelect value={locale} label={t("Interface language")} onChange={changeLocale} compact={compact} />;
}

export function LanguageProvider({ initialLocale, title, children }: {
  initialLocale: Locale;
  title: string;
  children: ReactNode;
}) {
  const [locale, setLocale] = useState(initialLocale);
  const language = languageTools(locale);

  const changeLocale = useCallback((value: string) => {
    const next = readLocale(value);
    setLocale(next);
    document.cookie = languageCookie + "=" + next + "; Path=/; Max-Age=31536000; SameSite=Lax";
    document.documentElement.lang = next;
    document.title = translate(next, title);
  }, [title]);

  return <LanguageContext.Provider value={{ ...language, changeLocale }}>
    {children}
  </LanguageContext.Provider>;
}
