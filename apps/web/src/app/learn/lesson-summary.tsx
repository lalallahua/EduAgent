import Link from "next/link";
import {useEffect, useState} from "react";
import {useDraft, type SaveDraft} from "./use-draft";
import {useLanguage} from "../language";
import type {LectureLoad} from "./lecture-player";
import {useData} from "../space";

type Summary = {seconds:number;attempts:number;passed:number;
  concepts:{title:string;mastery:number;scene:string;lesson:string}[]};

export function LessonSummary({path,version,review}:{path:string;version:string;review:(scene:string)=>void}){
  const {locale,t,errorText}=useLanguage();
  const zh=locale==="zh-CN";
  const {data,error}=useData<Summary>(path+"/summary");
  if(!data)return <p role="status">{error?errorText(error):t("Loading…")}</p>;
  const {seconds,concepts,passed,attempts}=data;
  const weak=concepts.filter(c=>c.mastery<.75);
  const next=weak[0]??concepts[0];
  return <section className="lesson-summary">
    <span className="ea-pill" data-tone="success">✓ {t("Completed")}</span>
    <h2>{zh?"本次学习总结":"Lesson summary"}</h2>
    <dl>
      <div><dt>{zh?"本次学习时长":"Active study time"}</dt><dd>{Math.floor(seconds/60)} {zh?"分":"min"} {seconds%60} {zh?"秒":"s"}</dd></div>
      <div><dt>{zh?"通过 / 作答":"Passed / attempts"}</dt><dd>{attempts?passed+" / "+attempts:"—"}</dd></div>
      <div><dt>{zh?"薄弱知识点":"Needs review"}</dt><dd>{concepts.length?weak.length:"—"}</dd></div>
    </dl>
    <h3>{t("Estimated mastery")}</h3>
    {concepts.map(c=><div className="summary-skill" key={c.scene}>
      <span>{c.title}</span><progress value={c.mastery} max={1}/><strong>{Math.round(100*c.mastery)}%</strong>
    </div>)}
    {!concepts.length&&<p>{t("Complete a quiz or practice to see your progress.")}</p>}
    <div className="summary-next">
      <h3>{zh?"下一步":"Next step"}</h3>
      {next?<><p>{weak.length?(zh?"先回到薄弱知识点，不看讲稿独立重做，再对照讲解。":"Try the weakest topic again independently, then compare with the explanation."):
        (zh?"尝试换一个例子解释这个知识点，再完成迁移练习。":"Explain this concept with a different example, then try a transfer exercise.")}</p>
        <button className="ea-link" onClick={()=>review(next.scene)}>{next.lesson} →</button></>:
        <p>{zh?"回看课件并用自己的话写下要点。完成一次测验后即可查看掌握度。":"Revisit the slides and summarize the main idea before testing yourself."}</p>}
    </div>
    <div className="flex flex-wrap gap-3">
      <Link className="ea-button ea-button--primary" href={"/profile?tab=report&version="+version}>{t("Study report")}</Link>
      <Link className="ea-button" href={"/profile?tab=review&version="+version}>{t("Review schedule")}</Link>
      <Link className="ea-button" href={"/profile?tab=notes&version="+version}>{t("My notes")}</Link>
    </div>
  </section>
}

export function CourseNote({path,load,save}:{path:string;load:LectureLoad;save:SaveDraft}){
  const {t,errorText,locale}=useLanguage();
  const [value,setValue]=useState<string>();
  const [loadError,setError]=useState("");
  const {edit,persist,status,error}=useDraft(path,load,save);
  const label=status==="saved"?t("Saved"):status==="saving"?(locale==="zh-CN"?"保存中…":"Saving…"):"";
  useEffect(()=>{
    const ctrl=new AbortController();
    void load(path,undefined,{signal:ctrl.signal}).then(r=>r.json()).then(n=>setValue(n.body))
      .catch(e=>{if(!ctrl.signal.aborted)setError(e.message)});
    return ()=>ctrl.abort();
  },[path,load]);
  return <section className="course-note">
    <div><label htmlFor="course-notes">{t("Course notes")}</label><small role="status">{loadError||error?errorText(loadError||error):label}</small></div>
    <textarea id="course-notes" className="ea-input" rows={5} value={value??""} disabled={value===undefined}
        onBlur={persist} onChange={e=>{
          const body=e.target.value;
          setValue(body);
          edit({body});
        }}/>
  </section>
}
