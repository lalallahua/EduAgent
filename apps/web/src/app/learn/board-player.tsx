import {useEffect, useRef, useState} from "react";
import {progressAt} from "./timeline";
import {useLanguage} from "../language";
import {Whiteboard, type BoardAction} from "./course-features";

export function BoardPlayer({actions,steps,speech,load}:{
  actions:BoardAction[];steps:number[];speech:string;
  load:(path:string,data?:unknown,options?:{signal?:AbortSignal})=>Promise<Response>;
}){
  const zh=useLanguage().locale==="zh-CN";
  const [progress,setProgress]=useState(0);
  const [at,select]=useState(0);
  const [playing,play]=useState(false);
  const [status,setStatus]=useState("");
  const [all,showAll]=useState(false);
  const sound=useRef<HTMLAudioElement>(null);
  const resume=useRef(0);
  const cache=useRef(new Map<number,Promise<Blob>>());
  const seq=steps[at];
  const following=steps[at+1];
  useEffect(()=>{
    if(!playing)return;
    const audio=sound.current!;
    const ctrl=new AbortController();
    let url="";
    function prepare(id:number){
      const pending=cache.current.get(id);
      if(pending)return pending;
      const audio=load(speech+id).then(r=>r.blob()).catch(error=>{cache.current.delete(id);throw error});
      cache.current.set(id,audio);
      return audio;
    }
    prepare(seq).then(blob=>{
      if(ctrl.signal.aborted)return;
      audio.src=url=URL.createObjectURL(blob);
      audio.currentTime=resume.current;
      if(following)void prepare(following).catch(()=>{});
      return audio.play();
    }).catch((error:Error)=>{
      if(ctrl.signal.aborted)return;
      play(false);
      if(/quota|429/i.test(error.message)){setStatus(zh?"今日调用已达上限，可手动翻步":"Daily limit reached. Use manual steps.");return}
      setStatus(zh?"语音暂不可用，可手动翻步或重试":"Audio unavailable. Step through or retry.");
    });
    return ()=>{ctrl.abort();audio.pause();URL.revokeObjectURL(url)};
  },[seq,playing,speech,load,zh,following]);

  function jump(to:number,run=false){
    setProgress(0);resume.current=0;select(to);play(run);showAll(false);
    setStatus(run?(zh?"准备语音…":"Preparing audio…"):"");
  }
  function toggle(){
    if(playing){
      resume.current=sound.current!.currentTime;play(false);setStatus("");
    }else if(all)jump(0,true);
    else {play(true);setStatus(zh?"准备语音…":"Preparing audio…")}
  }
  return <div>
    <audio ref={sound} onTimeUpdate={e=>setProgress(progressAt(e.currentTarget.currentTime,e.currentTarget.duration))} onPlaying={()=>setStatus("")} onEnded={()=>{
      if(at+1<steps.length)jump(at+1,true);
      else {play(false);showAll(true);resume.current=0}
    }}/>
    <div className="my-2 flex gap-1" aria-hidden>{steps.map((step,i)=><span key={step} className="h-1 flex-1 rounded-full bg-slate-200">
      <i className="block h-full rounded-full bg-teal-600" style={{width:100*(all||i<at?1:i===at?progress:0)+"%"}}/></span>)}</div>
    <Whiteboard actions={all?actions:actions.slice(0,at+1)} active={at}/>
    {!all&&<input className="w-full accent-teal-700" type="range" aria-label={zh?"板书语音进度":"Board narration"} min={0} max={1000} value={Math.round(progress*1000)}
      disabled={!playing} onChange={e=>{const audio=sound.current!;
        if(Number.isFinite(audio.duration)){const p=Number(e.target.value)/1000;audio.currentTime=p*audio.duration;resume.current=audio.currentTime;setProgress(p)}}}/>}
    <div className="flex flex-wrap items-center gap-2 pt-3">
      <button className="room-icon" disabled={!at} aria-label={zh?"上一步":"Previous step"} onClick={()=>jump(at-1)}>‹</button>
      <span>{at+1} / {steps.length}</span>
      <button className="room-icon" disabled={at+1===steps.length} aria-label={zh?"下一步":"Next step"} onClick={()=>jump(at+1)}>›</button>
      <button className="ea-button ea-button--primary" onClick={toggle}>
        {playing?(zh?"暂停":"Pause"):all?(zh?"重新讲解":"Replay"):(zh?"逐步讲解":"Play steps")}</button>
      <button className="ea-link" onClick={()=>{jump(all?0:steps.length-1);showAll(!all)}}>
        {all?(zh?"分步查看":"Step by step"):(zh?"查看全部":"Show all")}</button>
      <small role="status">{status}</small>
    </div>
  </div>
}
