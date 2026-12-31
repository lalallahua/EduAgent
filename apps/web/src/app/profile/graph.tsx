import { refineView } from "../back";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useLanguage } from "../language";
import { type Path, studyLink, useData, newest } from "../space";

type MapData = {paths:Path[];concepts:{
  key:string; title:string; aliases:string[];
  related:{key:string;title:string;similarity:number}[];
  refs:{version:string;number:number;source:string;before:{number:number;depth:number}[]}[];
}[]};

export default function Graph(){
  const {t}=useLanguage();
  const {data,error}=useData<MapData>("/study/map");
  const query=useSearchParams();
  const scope=query.get("v")??"";
  const search=query.get("q")??"";
  const selected=query.get("concept")??"";
  const paths=newest(data?.paths??[]);
  const versions=new Map(paths.map(p=>[p.id,p]));
  const term=search.trim().normalize("NFKC").toLowerCase();
  const concepts=(data?.concepts??[]).filter(c=>(!scope||c.refs.some(r=>r.version===scope))&&
    c.aliases.some(v=>v.toLowerCase().includes(term))).map(c=>{
      const refs=c.refs.map(r=>{
        const course=versions.get(r.version)!;
        return {...r,course,chapter:course.nodes[r.number-1]};
      });
      return {...c,refs,courses:new Set(refs.map(r=>r.course.course))};
    }).sort((a,b)=>b.courses.size-a.courses.size||b.refs.length-a.refs.length);
  const focus=concepts.find(c=>c.key===selected)??concepts[0];
  const links=focus?.refs??[];
  const h=links.length*112;
  return <section className="graph ea-panel ea-panel-body">
    <h2>{t("Knowledge map")}</h2><p>{t("Explore matching terms, related concepts and prerequisite chapters.")}</p>
    <div className="graph-layout"><aside>
      <select className="ea-input" aria-label={t("Courses")} value={scope} onChange={e=>refineView({v:e.target.value,concept:""})}>
        <option value="">{t("All courses")}</option>{paths.map(p=><option key={p.id} value={p.id}>{p.title}</option>)}
      </select>
      <input className="ea-input" type="search" placeholder={t("Find concept")} value={search} onChange={e=>refineView({q:e.target.value,concept:""})}/>
      <div>{concepts.map(c=><button key={c.key} onClick={()=>refineView({concept:c.key})} aria-pressed={c===focus}>
        <span>{c.title}</span><b>{c.courses.size}</b></button>)}</div>
    </aside>
    {focus?<div className="graph-view">
      <div>
      <div className="graph-origin"><strong>{focus.title}</strong><span>{focus.courses.size} {t("Courses")}</span></div>
      {focus.aliases.slice(1).map(alias=><small key={alias} className="block text-center mt-2">{alias}</small>)}
      {!!focus.related.length && <div className="grid gap-2 mt-4 text-center text-xs">
        <strong>{t("Semantic similarity")}</strong>
        {focus.related.map(x=><button key={x.key} className="rounded-xl border border-emerald-200 bg-white p-2 wrap-anywhere"
          onClick={()=>refineView({q:"",v:"",concept:x.key})}>{x.title} · {Math.round(x.similarity*100)}%</button>)}
      </div>}
      </div>
      <div className="graph-branches"><svg width="100%" height="100%" viewBox={"0 0 100 "+h} preserveAspectRatio="none" aria-hidden="true">
        {links.map((link,i)=><path key={i} vectorEffect="non-scaling-stroke" d={"M0 "+h/2+" C50 "+h/2+" 50 "+(i*112+56)+" 100 "+(i*112+56)}
          fill="none" stroke={link.chapter.mastered?"#09ae81":"#98cdbb"} strokeWidth="2"/>)}
      </svg>
      <div className="graph-links">{links.map(({course,chapter,source,before})=>
        <article key={course.id+chapter.number}>
          <Link href={"/courses/"+course.course+"?v="+course.id}>{course.title}</Link>
          <small>{t("Chapter")} {chapter.number} · {source}</small>
          {!!before.length && <div className="flex flex-wrap gap-x-2 text-xs">{before.map(b=>
            <Link key={b.number} className="ea-link" href={course.nodes[b.number-1].available?
              studyLink(course,"&chapter="+b.number):"/courses/"+course.course+"?v="+course.id}>
              {t(b.depth===1?"Prerequisites":"Earlier prerequisite")} · {b.number}</Link>)}</div>}
          <div className="row"><span>{chapter.mastery===null?t("Not assessed"):Math.round(100*chapter.mastery)+"%"}</span>
            {chapter.available && <Link className="ea-link" href={studyLink(course,"&chapter="+chapter.number)}>{t("Study this chapter")} →</Link>}</div>
        </article>)}</div></div>
    </div>:<p>{error||t(data?"No matching concepts":"Loading…")}</p>}
    </div>
  </section>;
}
