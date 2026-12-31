import { useEffect, useRef } from "react";
import { request } from "@/lib/studio-api";

export function useActivity(session?: string) {
  const sync=useRef<()=>Promise<unknown>>(async()=>{});
  useEffect(()=>{
    if(!session)return;
    let seconds=0;
    let lastAction=0;
    const touch=()=>{lastAction=Date.now()};
    const flush=async()=>{
      if(!seconds)return;
      const count=seconds;
      seconds=0;
      await request("/study/activity/"+session,"POST",{seconds:count},{keepalive:true});
    };
    sync.current=flush;
    const events=["pointerdown","keydown","wheel","input"];
    for(const name of events) window.addEventListener(name,touch);
    const timer=setInterval(()=>{
      if(document.hidden)return;
      const playing=Array.from(document.querySelectorAll("audio")).some(a=>!a.paused);
      const interactive=!document.querySelector(".lecture-play") || document.querySelector("#classroom-sidebar:not([hidden]),#classroom-stage-composer");
      if(playing || (interactive && Date.now()-lastAction<30000))seconds++;
      if(seconds>=30)flush();
    },1000);
    void request("/study/activity/"+session,"POST",{seconds:0});
    window.addEventListener("pagehide",flush);
    return ()=>{
      for(const name of events)window.removeEventListener(name,touch);
      window.removeEventListener("pagehide",flush);
      clearInterval(timer);void flush();sync.current=async()=>{};
    };
  },[session]);
  return ()=>sync.current();
}
