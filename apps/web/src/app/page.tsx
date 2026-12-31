"use client";

import Link from "next/link";

import { Arrow, CourseArt } from "./illustrations";
import { useLanguage } from "./language";
import { Recent, useData, type History } from "./space";
import { Feedback, PanelHeading } from "@/lib/ui";


export default function Dashboard() {
  const { t, errorText } = useLanguage();
  const {data,error,reload}=useData<History>("/study/history");
  const recent=data?.visits.filter((v,i,all)=>v.status!=="completed" && all.findIndex(x=>x.course===v.course)===i).slice(0,3);
  return <main className="ea-page home">
    <h1 className="sr-only">{t("Home")}</h1>
    <div className="home-choices">
      <Link href="/courses#new-course">
        <CourseArt />
        <h2>{t("Create course")}</h2>
        <p>{t("Build a lesson from a topic, a paper or your own materials.")}</p>
        <span>{t("Start creating")}<Arrow /></span>
      </Link>
      <Link href="/learn">
        <CourseArt study />
        <h2>{t("Self-paced learning")}</h2>
        <p>{t("Choose a topic for your AI class or resume a lesson.")}</p>
        <span>{t("Start learning")}<Arrow /></span>
      </Link>
    </div>
    {error && <div className="mb-4"><Feedback state="error" title={t("Could not load courses")} detail={errorText(error)}
      action={<button className="ea-button" type="button" onClick={reload}>{t("Retry")}</button>} /></div>}
    {!!recent?.length && <section className="ea-panel">
      <div className="ea-panel-body"><PanelHeading title={t("Continue learning")}
        actions={<Link className="ea-link" href="/profile?tab=history">{t("Learning history")} →</Link>} /></div>
      <Recent visits={recent}/>
    </section>}
  </main>;
}
