"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import {refineView} from "../back";
import { useLanguage } from "../language";
import { useData, newest, type Path } from "../space";
import type { Turn } from "./answers";
import Markdown from "react-markdown";
import math from "remark-math";
import gfm from "remark-gfm";
import katex from "rehype-katex";
import highlight from "rehype-highlight";
import "katex/dist/katex.min.css";
import "highlight.js/styles/github.css";
import { api, request, readEvents } from "@/lib/studio-api";
import { Arrow } from "../illustrations";

type Material = {id:string;title:string;course:string};
export default function Knowledge(){
  const {locale,t,errorText}=useLanguage();
  const query=useSearchParams();
  const [thread,pick]=useState(query.get("thread")??"");
  const [partial,stream]=useState("");
  const [question,ask]=useState("");
  const sources=query.get("sources")==="none"?[]:query.get("sources")?.split(",")??["courses","materials"];
  const course=query.get("course")??"";
  const material=query.get("material")??"";
  const [busy,setBusy]=useState(false);
  const [error,fail]=useState("");
  const history=useData<Turn[]>("/knowledge/turns");
  const paths=useData<Path[]>("/study/paths");
  const materials=useData<Material[]>("/study/materials");
  const bottom=useRef<HTMLDivElement>(null);
  const turns=history.data??[];
  const items=turns.filter(item=>item.thread===thread).reverse();
  const latest=items.at(-1)?.id;
  useEffect(()=>{
    if(!latest)return;
    const anchor=document.getElementById(location.hash.slice(1));
    (anchor??bottom.current)?.scrollIntoView({block:"nearest"});
  },[latest]);
  function change(id:string){
    pick(id);ask("");fail("");
    const url=new URL(location.href);
    url.hash="";
    if (id) url.searchParams.set("thread",id);
    else url.searchParams.delete("thread");
    window.history.replaceState(null,"",url);
  }
  async function save(turn:Turn){
    try{await api("/knowledge/turns/"+turn.id+"?saved="+!turn.saved,"PATCH");history.reload()}
    catch(e){fail((e as Error).message)}
  }
  const names=turns.filter((turn,i)=>turns.findIndex(a=>a.thread===turn.thread)===i);
  const day=(stamp:string)=>new Date(stamp).toLocaleDateString(locale);
  async function edit(remove:boolean){
    const title=remove ? "" : window.prompt(t("Rename"),items[0].title||items[0].question)?.trim();
    if(remove?!window.confirm(t("Delete this conversation including saved answers?")):!title)return;
    try {
      await api("/knowledge/threads/"+thread,remove?"DELETE":"PATCH",remove?undefined:{title});
      if(remove)change("");
      history.reload();
    }catch(e){fail((e as Error).message)}
  }
  return <main className="ea-page personal"><h1 className="sr-only">{t("Knowledge Q&A")}</h1>
    <div className="qa-grid ea-panel">
      <aside><button className="ea-button ea-button--primary" disabled={busy} onClick={()=>change("")}>＋ {t("New conversation")}</button>
        {items.length>0 && <div className="qa-actions"><button disabled={busy} onClick={()=>edit(false)}>{t("Rename")}</button>
          <button disabled={busy} onClick={()=>edit(true)}>{t("Delete")}</button></div>}
        {names.map((turn,i)=><div key={turn.id}>
          {(!i||day(names[i-1].created_at)!==day(turn.created_at))&&<small>{day(turn.created_at)}</small>}
          <button className="block w-full" disabled={busy} aria-pressed={turn.thread===thread} onClick={()=>change(turn.thread)}>{turn.title||turn.question}</button></div>)}</aside>
      <section>
        <div className="qa-stream">
          {!items.length && !busy && <div className="qa-empty"><span>✧</span><h2>{t("What would you like to explore?")}</h2>
            <p>{t("Search your materials and courses, then follow the citations.")}</p></div>}
          {items.map(turn=><article key={turn.id} id={"turn-"+turn.id}>
            <h3>{turn.question}</h3>
            <Markdown remarkPlugins={[math,gfm]} rehypePlugins={[katex,highlight]} skipHtml>{turn.answer||t("No matching evidence. Try another question or source.")}</Markdown>
            {turn.citations.map(c=><details key={c.number}><summary>[{c.number}] {c.title} {c.page_no&&" · p."+c.page_no}</summary>
              <p className="whitespace-pre-wrap">{c.text}</p>
              {c.scene_id&&<Link className="ea-link" onNavigate={()=>window.history.replaceState(null,"","#turn-"+turn.id)} href={"/learn?version="+c.version_id+"&scene="+c.scene_id}>{t("Open lesson")} →</Link>}
            </details>)}
            {turn.answer&&<button className="ea-link" onClick={()=>save(turn)}>{t(turn.saved?"Remove from notes":"Save to notes")}</button>}
          </article>)}
          {busy&&<article><h3>{question}</h3><p className="whitespace-pre-wrap" role="status">{partial||t("Searching...")}</p></article>}
          {(error||history.error||paths.error||materials.error)&&<p role="alert">{errorText(error||history.error||paths.error||materials.error)}</p>}
          <div ref={bottom}/>
        </div>
        <form onSubmit={async e=>{
          e.preventDefault();setBusy(true);fail("");
          try{
            stream("");const response=await request("/knowledge/stream","POST",{question:question.trim(),thread:thread||null,
              sources,locale,course_id:course||null,material_id:sources.includes("materials")&&material?material:null});
            await readEvents(response,(event,item)=>{
              if(event==="delta"){stream(s=>s+(item as {text:string}).text);bottom.current?.scrollIntoView({block:"nearest"})}
              if(event==="answer"){change((item as Turn).thread);history.reload()}
              if(event==="error")fail((item as {message:string}).message);
            });
          }catch(err){fail((err as Error).message)}finally{setBusy(false)}
        }}>
          <fieldset disabled={busy}>
            <div className="qa-scopes">{[["materials","Search materials"],["courses","Courses"],["conversations","My conversations"]].map(([id,name])=>
              <label key={id}><input type="checkbox" checked={sources.includes(id)} onChange={e=>refineView({sources:(e.target.checked?[...sources,id]:sources.filter(s=>s!==id)).join(",")||"none"})}/> {t(name)}</label>)}
              <select aria-label={t("Courses")} value={course} onChange={e=>refineView({course:e.target.value,material:""})}>
                <option value="">{t("All courses")}</option>
                {newest(paths.data??[]).map(p=><option value={p.course} key={p.course}>{p.title}</option>)}
              </select>
              {sources.includes("materials")&&<select aria-label={t("Search materials")} value={material} onChange={e=>refineView({material:e.target.value})}>
                <option value="">{t("All materials")}</option>
                {materials.data?.filter(m=>!course||m.course===course).map(m=><option value={m.id} key={m.id}>{m.title}</option>)}
              </select>}
            </div>
            <div className="qa-input">
              <textarea aria-label={t("Question")} placeholder={t("Ask a question or follow up…")} value={question} maxLength={1600} onChange={e=>ask(e.target.value)}/>
              <button aria-label={t("Send")} className="ea-button ea-button--primary" disabled={!sources.length||question.trim().length<2}><Arrow/></button>
            </div>
          </fieldset>
        </form>
      </section>
    </div>
  </main>;
}