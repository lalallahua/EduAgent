import {useLanguage} from "./language";

export function DesignFields({design,depth,style,level}:{design:string;depth:string;style:(s:string)=>void;level:(s:string)=>void}){
  const {t}=useLanguage();
  return <>
    <label>{t("Slide design")}<select className="ea-input" value={design} onChange={e=>style(e.target.value)}>
      {Object.entries({fresh:"Fresh classroom",academic:"Academic",tech:"Technology blue",board:"Chalkboard",visual:"Illustrated",experiment:"Lab report"}).map(([id,name])=>
        <option key={id} value={id}>{t(name)}</option>)}
    </select></label>
    <label>{t("Lesson detail")}<select className="ea-input" value={depth} onChange={e=>level(e.target.value)}>
      {Object.entries({compact:"Concise",standard:"Standard",deep:"In depth"}).map(([id,name])=><option key={id} value={id}>{t(name)}</option>)}
    </select></label>
  </>;
}
