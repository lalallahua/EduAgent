"use client";

import { BackButton } from "@/app/back";
import { useParams, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useLanguage } from "@/app/language";
import { TutorFace } from "@/app/illustrations";
import { Cover, Recent, studyLink, useData, type Path, type History } from "@/app/space";
import { teacherStyles } from "@/app/learn/course-features";
import { Feedback } from "@/lib/ui";

export default function CourseDetail(){
  const {t}=useLanguage();
  const {courseId}=useParams();
  const version=useSearchParams().get("v");
  const {data,error}=useData<{paths:Path[]}>("/study/map");
  const history=useData<History>("/study/history");
  const path=data?.paths.find(p=>p.course===courseId && (!version || version===p.id));
  const recent=history.data?.visits.find(v=>v.version===path?.id);
  if(!path)return <main className="ea-page"><BackButton /><Feedback state={data||error?"error":"loading"} title={error||t(data?"Course not found":"Loading…")}/></main>;
  const teacher=recent?.teacher_style??path.teacher??"guided";
  return <main className="ea-page personal">
    <BackButton />
    <section className="course-intro ea-panel">
      <Cover path={path} title={path.title}/>
      <div><small>{t("Version {version}",{version:path.version})} · {path.nodes.length} {t("Chapters")}</small>
        <h1>{path.title}</h1><p>{path.description}</p>
        <div className="card-buttons">
          <TutorFace style={teacher}/><span>{t(teacherStyles[teacher])}</span>
          <Link className="ea-button ea-button--primary" href={recent?"/learn?session="+recent.id:studyLink(path)}>{t(recent?"Continue learning":"Start learning")}</Link>
          {path.owned && <Link className="ea-button" href={"/courses/"+courseId+"/studio"}>{t("Studio")}</Link>}
          <Link className="ea-link" href={"/profile?tab=notes&version="+path.id}>{t("My notes")}</Link>
        </div>
      </div>
    </section>
    {recent && <section className="ea-panel"><Recent visits={[recent]}/></section>}
    <div className="row"><h2>{t("Learning path")}</h2><Link className="ea-link" href={"/profile?tab=graph&v="+path.id}>{t("Knowledge map")} →</Link></div>
    <ol className="path-list">{path.nodes.map(n=><li className="ea-panel" data-next={path.next===n.number} key={n.number}>
      <span className="step-number">{n.number}</span>
      <div><div className="row"><h3>{n.title}</h3>
        <b>{t(!n.available?"In preparation":n.mastered?"Mastered":path.next===n.number?"Recommended next":"Available")}</b></div>
        <p>{n.objective}</p>
        <div className="skill-tags">{n.skills.map(skill=><span key={skill}>{skill}</span>)}</div>
        <small>{n.needs.length>0 && t(n.explicit?"Prerequisites":"Previous chapter")+" "+n.needs.join(", ")+" · "}
          {n.mastery===null?t("Not assessed"):t("Estimated mastery")+" "+Math.round(n.mastery*100)+"%"}
          {n.errors>0 && " · "+t("Review recommended")}</small>
        {n.prior_course && <p>{t("Related mastery")} · {n.prior_course}</p>}
        {n.alternative && <Link className="block ea-link" href={"/learn?version="+n.alternative.version+"&chapter="+n.alternative.chapter}>
          {t("Try a different explanation")} · {n.alternative.title} →</Link>}
        <details><summary>{t("Scenes")} · {n.scenes.length}</summary>
          {n.scenes.map(sc=><Link key={sc.id} className="block ea-link" href={studyLink(path,"&scene="+sc.id)}>{sc.title}</Link>)}
        </details>
      </div>
      {n.available && <Link className="ea-button" href={studyLink(path,"&chapter="+n.number)}>{t("Study this chapter")}</Link>}
    </li>)}</ol>
  </main>;
}
