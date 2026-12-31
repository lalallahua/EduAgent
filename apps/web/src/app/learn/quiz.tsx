import {useEffect, useState} from "react";
import {useDraft, type SaveDraft} from "./use-draft";
import {useLanguage} from "../language";
import {useLesson} from "../preferences";
import type {LectureLoad} from "./lecture-player";

type Answer = string|string[];
type Question = {id:string; type:string; stem:string; options:string[]};
type Result = {questionId:string;correct:boolean;explanation?:string;aiComment?:string;answer?:string[]};
type Attempt = {attemptId:string;state:{next?:{mode:"review"|"transfer"|"practice";scene:string;title:string};phase:string;answers:Record<string,Answer>;results?:Result[]}};

export function Quiz({questions,load,path,go,save,onMiss}:{onMiss?:()=>void;save:SaveDraft;go:(scene:string)=>void;questions:Question[];load:LectureLoad;path:string}){
  const {t,errorText}=useLanguage();
  const {settings:{language}}=useLesson();
  const [attempt,setAttempt]=useState<Attempt>();
  const [busy,setBusy]=useState(false);
  const [error,fail]=useState("");
  const {edit,flush,error:saveError}=useDraft(path,load,save);

  useEffect(()=>{
    const ctrl=new AbortController();
    void load(path,undefined,{signal:ctrl.signal}).then(r=>r.json()).then(setAttempt)
      .catch(e=>{if(!ctrl.signal.aborted)fail(e.message)});
    return ()=>ctrl.abort();
  },[path,load]);

  if(!attempt)return <p>{error?errorText(error):t("Loading…")}</p>;
  const {answers,results}=attempt.state;
  const reviewed=attempt.state.phase==="reviewed";
  function choose(id:string,value:Answer){
    const draft={attemptId:attempt!.attemptId,state:{phase:"draft",answers:{...answers,[id]:value}}};
    fail("");
    setAttempt(draft);
    edit({attempt_id:draft.attemptId,phase:"draft",answers:draft.state.answers,locale:language});
  }
  return <form className="space-y-4" onSubmit={async e=>{
    e.preventDefault();
    setBusy(true);fail("");
    try{
      await flush();
      const response=await load(path,{attempt_id:attempt.attemptId,phase:reviewed?"retry":"submitted",answers,locale:language});
      const result=await response.json();
      setAttempt(result);
      if(!reviewed && result.miss_streak>=2) onMiss?.();
    }catch(e){
      fail((e as Error).message);
    }finally{setBusy(false)}
  }}>
    {questions.map((q,i)=>{
      const multi=["multiple_choice","multi_choice","multiple_select"].includes(q.type);
      const value=answers[q.id];
      const selected=Array.isArray(value)?value:value?[value]:[];
      const result=results?.find(r=>r.questionId===q.id);
      return <fieldset className="ea-panel ea-panel-body space-y-3" key={q.id} disabled={busy||reviewed}>
        <legend className="font-semibold">{i+1}. {q.stem}</legend>
        {q.options.length?q.options.map((option,index)=>{
          const id=String(index);
          return <label key={id} className="flex gap-3 rounded-lg p-3 has-checked:bg-emerald-50">
            <input type={multi?"checkbox":"radio"} name={q.id} checked={selected.includes(id)}
              onChange={e=>choose(q.id,multi?e.target.checked?[...selected,id]:selected.filter(s=>s!==id):id)}/>
            {option}{result?.answer?.includes(id)?" ✓":""}
          </label>
        }):<textarea aria-label={q.stem} className="ea-input" value={value??""} onChange={e=>choose(q.id,e.target.value)}/>}
        {result&&<div role="status"><strong>{t(result.correct?"Correct":"Incorrect")}</strong>
          <p>{result.aiComment}</p><p>{result.explanation}</p></div>}
      </fieldset>
    })}
    {reviewed&&attempt.state.next&&<button type="button" className="ea-button ea-button--primary"
      onClick={()=>go(attempt.state.next!.scene)}>
      {language==="zh-CN"?{review:"回看讲解",transfer:"迁移应用",practice:"继续练习"}[attempt.state.next.mode]:attempt.state.next.mode}
      {" · "}{attempt.state.next.title} →</button>}
    {(saveError||error)&&<p role="alert">{errorText(saveError||error)}</p>}
    <button className="ea-button ea-button--primary" disabled={busy||(!reviewed&&questions.some(q=>!answers[q.id]?.length))}>
      {t(busy?"Preparing…":reviewed?"Try again":"Submit answer")}</button>
  </form>
}
