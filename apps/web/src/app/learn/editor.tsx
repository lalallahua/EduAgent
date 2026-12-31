import {useEffect, useRef, useState} from "react";
import {useLanguage} from "../language";

type Editor = {dispose():void;getValue():string;onDidChangeModelContent(fn:()=>void):void;updateOptions(opts:object):void};
type Api = {editor:{create(el:HTMLElement,opts:object):Editor}};
type Loader = {config(opts:object):void;(deps:string[],ok:()=>void,fail:()=>void):void};
let ready:Promise<Api>|undefined;
function monaco(){
  return ready??=new Promise<Api>((resolve,reject)=>{
    const host=window as unknown as {require:Loader;monaco:Api};
    const loader=document.createElement("script");
    loader.src="/code-editor/vs/loader.js";
    loader.onload=()=>{
      host.require.config({paths:{vs:"/code-editor/vs"}});
      host.require(["vs/editor/editor.main"],()=>resolve(host.monaco),reject);
    };
    loader.onerror=reject;
    document.head.append(loader);
  });
}

const languages:Record<string,string>={js:"javascript",mjs:"javascript",ts:"typescript",css:"css",html:"html",md:"markdown",json:"json",py:"python"};
export function CodeEditor({file,text,locked,change,save}:{
  file:string;text:string;locked:boolean;change:(text:string)=>void;save:()=>void;
}){
  const {t}=useLanguage();
  const host=useRef<HTMLDivElement>(null);
  const [editor,setEditor]=useState<Editor>();
  const [plain,setPlain]=useState(false);
  const initial=useRef(text);
  const update=useRef(change);
  useEffect(()=>{update.current=change},[change]);
  useEffect(()=>{
    let active=true;
    let view:Editor;
    void monaco().then(api=>{
      if(!active)return;
      view=api.editor.create(host.current!,{value:initial.current,language:languages[file.split(".").pop()!],
        automaticLayout:true,minimap:{enabled:false},fontSize:14,scrollBeyondLastLine:false,tabSize:2});
      view.onDidChangeModelContent(()=>update.current(view.getValue()));
      setEditor(view);
    }).catch(()=>{if(active)setPlain(true)});
    return ()=>{active=false;view?.dispose()};
  },[file]);
  useEffect(()=>{editor?.updateOptions({readOnly:locked})},[editor,locked]);
  return <div onKeyDown={e=>{if((e.ctrlKey||e.metaKey)&&e.key==="s"){e.preventDefault();save()}}}>
    {plain?<textarea className="ea-input min-h-72 font-mono" aria-label={t("Project file")} value={text}
      readOnly={locked} onChange={e=>change(e.target.value)}/>:<div ref={host} className="h-80 rounded-lg border border-slate-200"/>}
  </div>;
}
