"use client";

import Link from "next/link";
import { Equation } from "./equation";
import { useEffect, useState } from "react";
import { api } from "@/lib/studio-api";
import { useLanguage } from "./language";
import type { TeacherStyle } from "./learn/course-features";
import type { Code } from "./preferences";

export type Visit = {
  id:string; version:string; course:string; title:string; chapter:string; lesson:string; scene:string;
  seen:string; seconds:number; scene_index:number; page:number|null; total:number; status:string;
  teacher_style:TeacherStyle; positions:Record<string,{paragraph:number;seconds:number}>;
};
export type History = { visits:Visit[]; days:Record<string,number> };
export type Unit = {number:number; title:string; skills:string[]; objective:string; needs:number[]; explicit:boolean;
  priority:number; prior_course?:string; alternative?:{version:string;chapter:number;title:string};
  mastered:boolean; mastery:number|null; errors:number; ready:boolean; available:boolean;
  scenes:{id:string;title:string;type:string}[]};
type Item = {type:string;equation?:boolean;connector?:number[][];x:number;y:number;width:number;height:number;text?:string;fontSize?:number;color?:string;fill?:string};
export type Path = {id:string;course:string;title:string;description?:string;owned:boolean;public:boolean;version:number;
  teacher:TeacherStyle|null;language:Code|null; nodes:Unit[]; next:number|null; cover:Item[]|null};
export function useData<T>(path:string) {
  const [data,setData]=useState<T>();
  const [error,setError]=useState("");
  const [count,setCount]=useState(0);
  useEffect(()=>{
    let active=true;
    api<T>(path).then(value=>{if(active){setData(value);setError("")}})
      .catch(e=>{if(active)setError(e.message)});
    return ()=>{active=false};
  },[path,count]);
  return {data,error,reload:()=>setCount(n=>n+1)};
}
export function newest(paths: Path[]) {
  return paths.filter((item,i)=>paths.findIndex(p=>p.course===item.course)===i);
}
export function progress(v:Visit){
  return v.status==="completed" ? 100 : Math.min(99,Math.floor(v.scene_index*100/v.total));
}
export function studyLink(path:Path, target="") {
  return "/learn?version="+path.id+(path.language?"&lang="+path.language:"")+target;
}
export function Cover({path,title}:{path?:Path;title:string}) {
  const items=path?.cover;
  return <div className="course-cover" aria-hidden="true">
    {items?.some(e=>e.text) ? <svg viewBox="0 0 960 540">
      {items.map((item,i)=>item.connector ? <polyline key={i} fill="none" stroke={item.color} strokeWidth={2}
        points={item.connector.map(([x,y])=>[x+item.x,y+item.y].join(",")).join(" ")} />:item.text ? <foreignObject key={i} x={item.x} y={item.y} width={item.width} height={item.height}>
        <div style={{color:item.color,fontSize:item.fontSize??26,lineHeight:1.3,fontWeight:i===0?700:400}}>{item.equation?<Equation text={item.text}/>:item.text}</div>
      </foreignObject>:item.fill && <rect key={i} x={item.x} y={item.y} width={item.width} height={item.height} fill={item.fill}/>)}
    </svg> : <strong>{title}</strong>}
  </div>;
}
export function Recent({visits}:{visits:Visit[]}) {
  const {t,locale}=useLanguage();
  return <div className="visit-list">{visits.map(v=><article key={v.id}>
    <div><Link href={"/courses/"+v.course+"?v="+v.version}>{v.title}</Link>
      <p>{v.chapter} · {v.lesson} {v.page && " · PPT "+v.page}</p>
      <small>{new Date(v.seen).toLocaleString(locale)} · {t("Scene {scene} of {total}",{scene:Math.min(v.scene_index+1,v.total),total:v.total})}
        {v.seconds>0 && " · "+duration(v.seconds)} {Object.entries(v.positions).map(([lang,pos])=>
          <span key={lang}> · {lang} {t("Paragraph")} {pos.paragraph+1} · {duration(pos.seconds)}</span>)}</small>
    </div>
    <div className="visit-progress"><progress max="100" value={progress(v)}/><span>{progress(v)}%</span></div>
    <Link className="ea-button" href={"/learn?session="+v.id}>{t(v.status==="completed"?"Review lesson":"Continue learning")}</Link>
  </article>)}</div>;
}
export function duration(seconds:number){
  return Math.floor(seconds/60)+":"+String(Math.floor(seconds%60)).padStart(2,"0");
}
