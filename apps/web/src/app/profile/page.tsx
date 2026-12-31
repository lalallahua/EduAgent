"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { BackButton, refineView } from "../back";
import { useLanguage } from "../language";
import { Avatar, useProfile } from "../preferences";
import { Recent, useData, type History } from "../space";
import { StudyCenter } from "../learn/study";
import Settings from "./settings";
import Graph from "./graph";
import { SavedAnswers } from "../knowledge/answers";

const sections = {overview:"Overview",history:"Learning history",report:"Study report",review:"Review schedule",
  errors:"Mistake notebook",notes:"My notes",graph:"Knowledge map",settings:"Personal settings"};


function Activity({overview}:{overview:boolean}){
  const {data,error}=useData<History>("/study/history");
  const report=useData<{concepts:{days:number}[]}>("/study/report");
  const {t,locale}=useLanguage();
  const period=useSearchParams().get("days")==="30" ? 30 : 7;
  const [now]=useState(()=>Date.now());
  if(!data)return <p>{error||t("Loading…")}</p>;
  const {visits,days}=data;
  const times=Array.from({length:period},(_,i)=>{
    const date=new Date(now-(period-1-i)*86400000);
    const day=date.toLocaleDateString("sv-SE",{timeZone:"Asia/Shanghai"});
    return {day,value:days[day]??0};
  });
  const maximum=Math.max(...times.map(v=>v.value),1);
  const total=Object.values(days).reduce((sum,v)=>sum+v,0);
  const stats=[
    ["Courses",new Set(visits.map(v=>v.course)).size],
    ["Active minutes",Math.round(total/6)/10],
    ["Completed",new Set(visits.filter(v=>v.status==="completed").map(v=>v.course)).size],
    ["Due for review",report.data?.concepts.filter(c=>c.days<=0).length??"—"]
  ];
  return <>{overview && <>
    <div className="metrics">{stats.map(([name,value])=><article key={name}><small>{t(String(name))}</small><strong>{value}</strong></article>)}</div>
    <section className="ea-panel ea-panel-body">
      <div className="row"><h2>{t("Active learning time")}</h2><div className="segments">
        {[7,30].map(n=><button key={n} aria-pressed={period===n} onClick={()=>refineView({days:n===7?"":"30"})}>{n} {t("days")}</button>)}</div></div>
      <div className="trend">{times.map(({day,value},i)=><div key={day} title={day+" · "+value+"s"}>
        <i style={{height:Math.max(value/maximum*84,2)+"%"}}/><small>{period===7||i%5===0?day.slice(5):""}</small></div>)}</div>
      <p>{t("Time counts active work and playback in the foreground since tracking began.")}</p>
    </section></>}
    <section className="ea-panel"><div className="ea-panel-body row"><h2>{t("Learning history")}</h2>
      {overview&&<Link className="ea-link" href="/profile?tab=history">{t("View all")} →</Link>}</div>
      {!visits.length&&<p className="ea-panel-body">{t("No study sessions yet.")}</p>}
      <Recent visits={overview?visits.slice(0,3):visits}/>
      {!overview && <div className="history-links">{visits.map(v=><Link key={v.id} className="ea-link" href={"/learn?session="+v.id+"&panel=conversation"}>
        {new Date(v.seen).toLocaleDateString(locale)} · {v.title} · {t("Conversation")} →</Link>)}</div>}
    </section></>;
}

export default function Profile(){
  const {t}=useLanguage();
  const {user,signOut}=useProfile();
  const [logoutError,setLogoutError]=useState("");
  const query=useSearchParams();
  const section=query.get("tab")??"";
  const tab=Object.hasOwn(sections,section)?section:"overview";
  return <main className="ea-page personal">
    <h1 className="sr-only">{t("User center")}</h1>
    <div className="profile-grid">
      <aside className="ea-panel"><div className="identity"><Avatar user={user}/><strong>{user.name}</strong><small>{user.email}</small></div>
        <nav>{Object.entries(sections).map(([id,label])=><Link key={id} aria-current={tab===id?"page":undefined} href={"/profile?tab="+id}>{t(label)}</Link>)}
          <button type="button" className="profile-signout" onClick={()=>signOut().catch(e=>setLogoutError(e.message))}>
            <svg viewBox="0 0 24 24" aria-hidden="true" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M9 12h12m-5-5 5 5-5 5"/>
            </svg>{t("Sign out")}
          </button>
        </nav>
        {logoutError&&<p role="alert">{logoutError}</p>}
      </aside>
      <div className="profile-content" key={tab}>
        {(query.has("version") || query.has("v")) && <BackButton />}
        {(tab==="overview"||tab==="history")&&<Activity overview={tab==="overview"}/>}
        {tab==="settings"&&<Settings/>}
        {tab==="graph"&&<Graph/>}
        {["notes","errors","report","review"].includes(tab)&&<StudyCenter tab={tab} version={query.get("version")}/>}
        {tab==="notes"&&!query.has("version")&&<SavedAnswers/>}
      </div>
    </div>
  </main>;
}
