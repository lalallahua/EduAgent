import {useCallback, useEffect, useImperativeHandle, useRef, useState, type Ref} from "react";
import type {LectureLoad} from "./lecture-player";

export type SaveDraft = Ref<() => Promise<void>>;

// Keep one unsaved snapshot and serialize writes for this classroom resource.
export function useDraft(path:string, load:LectureLoad, save:SaveDraft) {
  const [status,setStatus]=useState<"idle"|"saving"|"saved">("idle");
  const [error,setError]=useState("");
  const draft=useRef<object>(undefined);
  const timer=useRef<ReturnType<typeof setTimeout>>(undefined);
  const writes=useRef(Promise.resolve());
  const flush=useCallback(()=>{
    clearTimeout(timer.current);
    const body=draft.current;
    if(!body)return writes.current;
    draft.current=undefined;
    const write=async()=>{
      try {
        await load(path,body,{keepalive:true});
        if(writes.current===current && !draft.current){
          setError("");
          setStatus("saved");
        }
      }catch(e){
        if(writes.current===current && !draft.current){
          draft.current=body;
          setError((e as Error).message);
        }
        throw e;
      }
    };
    const current:Promise<void>=writes.current.then(write,write);
    writes.current=current;
    return current;
  },[path,load]);
  useImperativeHandle(save,()=>flush);
  const persist=useCallback(()=>{
    // Background errors are displayed inline. Explicit navigation awaits flush directly.
    void flush().catch(()=>{});
  },[flush]);
  useEffect(()=>{
    window.addEventListener("pagehide",persist);
    return ()=>{window.removeEventListener("pagehide",persist);persist()};
  },[persist]);

  function edit(body:object) {
    draft.current=body;
    setStatus("saving");
    setError("");
    clearTimeout(timer.current);
    timer.current=setTimeout(persist,600);
  }
  return {edit,flush,persist,status,error};
}
