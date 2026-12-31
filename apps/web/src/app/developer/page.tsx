"use client";

import { BackButton } from "../back";
import { useSearchParams } from "next/navigation";
import { RunPanel } from "../learn/study";
import { useLanguage } from "../language";

export default function Developer(){
  const {t}=useLanguage();
  const trace=useSearchParams().get("trace");
  return <main className="ea-page personal">
    <h1 className="sr-only">{t("Developer center")}</h1>
    {trace&&<BackButton fallback="/developer" label={t("All runs")} />}
    <RunPanel key={trace} trace={trace??undefined}/>
  </main>;
}
