import {useEffect,useRef,useState} from "react";
import {api} from "@/lib/studio-api";
import {useLanguage} from "../language";
import {Avatar,LanguageField,useProfile,type Identity} from "../preferences";

function PasswordForm(){
  const {t}=useLanguage();
  const [status,show]=useState("");
  const [busy,setBusy]=useState(false);
  return <details className="ea-panel ea-panel-body password-settings">
    <summary>{t("Change password")}</summary>
    <form className="preference-grid" onSubmit={async e=>{
      e.preventDefault();
      const form=e.currentTarget, data=new FormData(form);
      if(data.get("password")!==data.get("repeat")){show("Passwords do not match");return}
      setBusy(true);
      try{
        await api("/account/password","POST",{current:data.get("current"),password:data.get("password")});
        form.reset();show("Password changed. Other sessions have been signed out.");
      }catch(e){show((e as Error).message)}finally{setBusy(false)}
    }}>
      <label className="wide">{t("Current password")}<input className="ea-input" type="password" autoComplete="current-password" required name="current" maxLength={128}/></label>
      <label>{t("New password")}<input className="ea-input" name="password" type="password" autoComplete="new-password" minLength={10} maxLength={128} required placeholder={t("At least 10 characters")}/></label>
      <label>{t("Confirm password")}<input className="ea-input" name="repeat" type="password" autoComplete="new-password" required/></label>
      <div className="wide card-buttons"><button className="ea-button ea-button--primary" disabled={busy}>{t("Update password")}</button><span role="status">{t(status)}</span></div>
    </form>
  </details>;
}

export default function Settings(){
  const {user,prefs,save,updateUser}=useProfile();
  const {t}=useLanguage();
  const [name,rename]=useState(user.name);
  const [value,set]=useState(prefs);
  const [busy,setBusy]=useState(false);
  const [status,show]=useState("");
  const [image,choose]=useState<ImageBitmap>();
  const [reset,clear]=useState(false);
  const [crop,move]=useState({x:50,y:50,zoom:1});
  const canvas=useRef<HTMLCanvasElement>(null);
  const picker=useRef<HTMLInputElement>(null);
  useEffect(()=>()=>image?.close(),[image]);
  useEffect(()=>{
    if(!image)return;
    const side=Math.min(image.width,image.height)/crop.zoom;
    canvas.current!.getContext("2d")!.drawImage(image,(image.width-side)*crop.x/100,
      (image.height-side)*crop.y/100,side,side,0,0,320,320);
  },[image,crop]);

  return <>
    <form className="ea-panel personal-settings" onChange={()=>show("")} onSubmit={async e=>{
      e.preventDefault();setBusy(true);
      try{
        if(image||reset||name.trim()!==user.name){
          const data=new FormData();
          data.set("name",name.trim());
          if(reset)data.set("reset","true");
          if(image){
            const blob=await new Promise<Blob>(resolve=>canvas.current!.toBlob(b=>resolve(b!),"image/png"));
            data.set("avatar",blob,"avatar.png");
          }
          const updated=await api<Identity>("/account/profile","PUT",data);
          updateUser(updated);choose(undefined);clear(false);rename(updated.name);
        }
        if(value.ui!==prefs.ui||value.language!==prefs.language)await save(value);
        show("Saved");
      }catch(e){show((e as Error).message)}finally{setBusy(false)}
    }}>
      <h2>{t("Personal information")}</h2>
      <div className="profile-photo">
        {image?<canvas ref={canvas} width={320} height={320} aria-label={t("Avatar preview")}/>:<Avatar user={{...user,name,avatar:reset?null:user.avatar}}/>}
        <div><div className="card-buttons">
          <input ref={picker} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={async e=>{
            const file=e.target.files?.[0];e.target.value="";if(!file)return;
            try{choose(await createImageBitmap(file));clear(false);move({x:50,y:50,zoom:1})}
            catch{show("Choose a JPG, PNG or WebP image")}
          }}/>
          <button type="button" className="ea-button ea-button--small" onClick={()=>picker.current?.click()}>{t("Change avatar")}</button>
          {(image||user.avatar&&!reset)&&<button type="button" className="ea-link" onClick={()=>{choose(undefined);clear(true);show("")}}>{t("Restore default avatar")}</button>}
        </div><small>JPG · PNG · WebP</small></div>
      </div>
      {image&&<div className="crop-controls">{(["zoom","x","y"] as const).map(k=>
        <label key={k}>{t({zoom:"Zoom",x:"Horizontal position",y:"Vertical position"}[k])}
          <input type="range" min={k==="zoom"?1:0} max={k==="zoom"?4:100} step={k==="zoom"?0.05:1}
            value={crop[k]} onChange={e=>move({...crop,[k]:Number(e.target.value)})}/></label>)}</div>}
      <div className="preference-grid">
        <label>{t("Nickname")}<input name="name" required maxLength={120} className="ea-input" value={name} onChange={e=>rename(e.target.value)}/></label>
        <label>{t("Email")}<input className="ea-input bg-slate-50 text-slate-500" value={user.email} readOnly/></label>
      </div>
      <h2>{t("Languages")}</h2>
      <div className="preference-grid">
        <label>{t("Interface language")}<LanguageField value={value.ui} change={ui=>set({...value,ui})}/></label>
        <label>{t("Teaching language")}<LanguageField value={value.language} change={language=>set({...value,language})}/></label>
      </div>
      <p>{t("The teaching language applies to new courses. Existing courses keep their original language.")}</p>
      <div className="card-buttons mt-5"><button disabled={busy||!name.trim()} className="ea-button ea-button--primary">{t("Save changes")}</button>
        <span role="status">{t(status)}</span></div>
    </form>
    <PasswordForm/>

  </>;
}
