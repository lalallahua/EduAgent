"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { refineView } from "../back";
import { CourseArt } from "../illustrations";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { useLanguage } from "@/app/language";
import { api } from "@/lib/studio-api";
import { courseState, useCourseCatalog } from "@/lib/courses";
import { Feedback, PanelHeading } from "@/lib/ui";
import Link from "next/link";
import {newest, studyLink, useData, progress, type History, type Path} from "../space";
import {JobList, type CourseJob} from "../learn/jobs";
import {StatusPill} from "@/lib/ui";

export default function Courses() {
  const { t, label, errorText } = useLanguage();
  const { courses, loading, error, reload } = useCourseCatalog();
  const params = useSearchParams();
  const query = params.get("q") ?? "";
  const filter = params.get("status") ?? "all";
  const group = params.get("group") ?? "All courses";
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [creationError, setCreationError] = useState("");
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const modal = dialog.current!;
    function syncDialog() {
      if (window.location.hash === "#new-course") modal.showModal();
      else modal.close();
    }
    syncDialog();
    window.addEventListener("hashchange", syncDialog);
    return () => window.removeEventListener("hashchange", syncDialog);
  }, []);

  const paths=useData<Path[]>("/study/paths");
  const history=useData<History>("/study/history");
  const tasks=useData<CourseJob[]>("/learning-courses/tasks");
  const [working,setWorking]=useState(false);
  const [issue,setIssue]=useState("");
  const active=tasks.data?.filter(job=>job.status!=="completed")??[];
  const generating=active.some(job=>!["failed","cancelled"].includes(job.status));
  const refresh=()=>{paths.reload();history.reload();tasks.reload();reload()};
  useEffect(()=>{
    if (!generating) return;
    const timer=setTimeout(refresh,10000);
    return ()=>clearTimeout(timer);
  });
  async function manage(id:string,action:string){
    setWorking(true);setIssue("");
    try{await api("/learning-courses/tasks/"+id+"/"+action,"POST");refresh()}
    catch(e){setIssue((e as Error).message)}finally{setWorking(false)}
  }
  async function copy(id:string){
    setWorking(true);setIssue("");
    try {const result=await api<{course_id:string}>("/catalog/"+id+"/copy","POST",{});
      router.push("/courses/"+result.course_id+"/studio")}
    catch(e){setIssue((e as Error).message);setWorking(false)}
  }
  const published=newest(paths.data??[]);
  const ids=new Set([...courses.map(c=>c.id),...published.map(c=>c.course)]);
  const entries=Array.from(ids).map(id=>{
    const own=courses.find(c=>c.id===id);
    const path=published.find(c=>c.course===id);
    const state=own?courseState(own):"published";
    const visit=history.data?.visits.find(v=>v.version===path?.id);
    const title=own?.title??path!.title;
    const description=own?.description??path?.description;
    return {id,own,path,state,visit,title,description};
  }).filter(c=>(group==="All courses" || (group==="Created by me" && c.own) ||
    (group==="My learning" && (c.visit || c.path?.teacher)) || (group==="Public courses" && c.path?.public))
    &&(filter==="all"||c.state===filter) && (c.title+" "+(c.description??"")).toLowerCase().includes(query.trim().toLowerCase()));
  const problem=error || paths.error || tasks.error || history.error || issue;
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!title.trim()) return;
    setCreating(true);
    setCreationError("");
    try {
      const course = await api<{ id: string }>("/courses", "POST", { title: title.trim(), description: description.trim() || null });
      router.replace("/courses/" + course.id + "/studio");
    } catch (failure) {
      setCreationError(failure instanceof Error ? failure.message : String(failure));
    } finally { setCreating(false); }
  }

  return <main className="ea-page course-library">
    <h1 className="sr-only">{t("My courses")}</h1>
    {active.length>0 && <JobList jobs={active} busy={working} manage={manage}
      enter={id=>{const path=paths.data?.find(p=>p.id===id);router.push(path?studyLink(path):"/learn?version="+id)}} />}
    <div className="library-bar">
      <nav className="segments">{["All courses","Created by me","My learning","Public courses"].map(item=>
        <button type="button" key={item} aria-pressed={group===item} onClick={()=>refineView({group:item === "All courses" ? "" : item})}>{t(item)}</button>)}</nav>
      <div className="course-filter">
        <input type="search" className="ea-input" aria-label={t("Search courses")} placeholder={t("Search courses")}
          value={query} onChange={event=>refineView({q:event.target.value})}/>
        <select className="ea-input" aria-label={t("Filter by status")} value={filter} onChange={event=>refineView({status:event.target.value==="all" ? "" : event.target.value})}>
          <option value="all">{t("All statuses")}</option>
          <option value="draft">{label("draft")}</option><option value="published">{label("published")}</option>
        </select>
        <a href="#new-course" className="ea-button ea-button--primary">＋ {t("Create course")}</a>
      </div>
    </div>
    {problem && <Feedback state="error" title={errorText(problem)} action={<button onClick={refresh}>{t("Retry")}</button>}/>}
    {loading || !paths.data ? <Feedback state="loading" title={t("Loading courses...")}/> :
      !entries.length && <Feedback state="empty" title={t("No matching courses.")}/>}
    <div className="shelf">
      {entries.map(({id,own,path,state,visit,title,description})=>{
        const detail="/courses/"+id, studio=detail+"/studio";
        const edit=own && state==="draft" && own.current_version_id;
        const job=active.find(j=>j.course_id===id);
        return <article key={id} className="ea-panel shelf-card">
          <Link href={path?detail:edit?studio:"/learn"} className="shelf-art">
            <small>{path ? path.nodes.length+" "+t("Chapters")+" · "+path.nodes.flatMap(n=>n.scenes).length+" "+t("Scenes") : label(state)}</small>
            <strong className="line-clamp-2">{path?.nodes[0]?.title??title}</strong>
            <svg viewBox="0 0 150 150" aria-hidden="true">{[0,1,2,3,4].map(n=><rect key={n} width="80" height="80" x="35" y="35" rx={10+n*4} transform={"rotate("+(n*12)+" 75 75)"}/>)}</svg>
          </Link>
          <div className="shelf-body">
            <div className="row"><StatusPill state={state}>{job?t("Course queue"):label(state)}</StatusPill>
              <small>{path?.public?t("Public lesson"):t("Personal course")}</small></div>
            <h2><Link href={path?detail:edit?studio:"/learn"}>{title}</Link></h2>
            <p className="line-clamp-2">{description}</p>
            {visit && <div className="visit-progress"><progress value={progress(visit)} max="100"/>{progress(visit)}%</div>}
            <div className="card-buttons">
              {path && <Link className="ea-button ea-button--primary" href={visit?"/learn?session="+visit.id:studyLink(path)}>
                {t(visit?visit.status==="completed"?"Review lesson":"Continue learning":"Start learning")}</Link>}
              <details className="course-more"><summary aria-label={t("More actions")}>•••</summary><div>
              {path && <Link className="ea-button" href={detail}>{t("Details")}</Link>}
              {own?.current_version_id && <Link className="ea-button" href={studio}>{t("Studio")}</Link>}
              {path?.public && <button className="ea-link" disabled={working} onClick={()=>copy(id)}>{t("Copy to my courses")}</button>}
            </div></details></div>
          </div>
        </article>
      })}
    </div>
      <dialog ref={dialog} id="new-course" className="course-create" aria-label={t("Create course")}
        onClose={() => {
          if (location.hash === "#new-course") window.history.replaceState(null, "", location.pathname + location.search);
          setCreationError("");
        }}>
        <div className="course-create-head">
          <CourseArt />
          <button className="ea-button" type="button" aria-label={t("Close")} onClick={() => dialog.current!.close()}>×</button>
        </div>
        <PanelHeading title={t("Create course")} />
        <form onSubmit={create} className="mt-4 space-y-3">
          <label className="ea-field">{t("Title")}
            <input className="ea-input" value={title} onChange={event => setTitle(event.target.value)} maxLength={200} autoFocus required />
          </label>
          <label className="ea-field">{t("Description (optional)")}
            <textarea className="ea-input min-h-24" value={description} onChange={event => setDescription(event.target.value)} />
          </label>
          {creationError && <Feedback state="error" title={t("Could not create course")} detail={errorText(creationError)} />}
          <button type="submit" disabled={creating || !title.trim()} className="ea-button ea-button--primary">
            {t(creating ? "Creating..." : "Create and open studio")}
          </button>
        </form>
      </dialog>
  </main>;
}
