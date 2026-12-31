import { useEffect, useRef, useState } from "react";
import { useLanguage } from "../language";
import { useData } from "../space";
import { Slide, type SlideContent } from "./slide";

const labels = {
  slide: ["课件", "Slide"], quiz: ["测验", "Quiz"], interactive: ["互动", "Interactive"],
  discussion: ["讨论", "Discussion"], pbl: ["实践", "Project"],
};
type Preview = {id: string; title: string} & (
  {type: "slide"; payload: SlideContent} |
  {type: Exclude<keyof typeof labels, "slide">; summary?: string}
);

export function SceneRail({path, current, close, disabled, jump}: {
  path: string; current: string; close: () => void; disabled: boolean; jump: (id: string) => void;
}) {
  const {locale, t, errorText} = useLanguage();
  const zh = locale === "zh-CN";
  const title = zh ? "教学场景" : "Teaching scenes";
  const {data, error, reload} = useData<Preview[]>(path + "?outline=true");
  const [selection, select] = useState({from: current, id: current});
  const selected = selection.from === current ? selection.id : current;
  const active = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [target, setTarget] = useState<Preview>();

  useEffect(() => {
    active.current?.scrollIntoView({block: "nearest"});
  }, [current, data]);

  function prompt(item: Preview, anchor: HTMLElement) {
    select({from: current, id: item.id});
    if (disabled || item.id === current) return;
    anchor.closest(".classroom-shell")?.querySelector<HTMLAudioElement>(".lecture-transport audio")?.pause();
    setTarget(item);
    const menu = dialog.current!;
    const bounds = anchor.getBoundingClientRect();
    menu.showModal();
    menu.style.left = Math.max(8, Math.min(bounds.right + 8, window.innerWidth - menu.offsetWidth - 8)) + "px";
    menu.style.top = Math.max(8, Math.min(bounds.top, window.innerHeight - menu.offsetHeight - 8)) + "px";
  }

  return <>
    <button type="button" tabIndex={-1} aria-label={zh?"收起场景":"Close scenes"} className="scene-backdrop" onClick={close}/>
    <aside id="scene-rail" aria-label={title}>
      <div className="scene-heading">
        <strong>{title}</strong>
        <button type="button" aria-label={zh?"收起场景":"Close scenes"} onClick={close}>
          <svg width="16" height="16" viewBox="0 0 16 16" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13"/></svg>
        </button>
      </div>
      {error && <div className="p-3 text-sm" role="alert">{errorText(error)} <button className="ea-link" onClick={reload}>{t("Retry")}</button></div>}
      {!data && !error && <p className="p-3 text-sm" role="status">{t("Loading…")}</p>}
      <ol className="scene-list">
        {data?.map((item,index) => {
          const here = item.id === current;
          const type = labels[item.type][zh?0:1];
          const caption = (index+1) + " · " + type + " · " + item.title;
          return <li key={item.id}>
            <button type="button" className="scene-thumb" ref={here ? active : undefined}
              aria-label={caption} title={caption} aria-current={here ? "step" : undefined}
              aria-pressed={selected===item.id} aria-haspopup="dialog"
              onContextMenu={e=>{e.preventDefault();prompt(item,e.currentTarget)}}
              onClick={e=>{
                if(e.detail===0 || window.matchMedia("(pointer: coarse)").matches) prompt(item,e.currentTarget);
                else select({from: current, id:item.id});
              }}>
              <span className="scene-face" aria-hidden="true">
                {item.type==="slide" ? <Slide payload={item.payload}/> :
                  <span className="scene-summary" data-kind={item.type}>
                    <b>{type}</b>
                    <strong>{item.title}</strong>
                    <span>{item.summary}</span>
                  </span>}
              </span>
              <span className="scene-caption">
                <span>{String(index+1).padStart(2,"0")}</span>
                <span className="truncate">{item.title}</span>
                {here && <i aria-label={zh?"当前场景":"Current scene"}/>}
              </span>
            </button>
          </li>;
        })}
      </ol>
      <span className="scene-help">{zh?"右键或按 Enter 跳转":"Right-click or press Enter to jump"}</span>
    </aside>
    <dialog ref={dialog} className="scene-prompt" aria-labelledby="scene-question" aria-describedby="scene-target"
      onKeyDown={e=>e.stopPropagation()} onClick={e=>{if(e.target===e.currentTarget)dialog.current?.close()}}>
      <div>
        <strong id="scene-question">{zh?"跳到这个场景学习？":"Jump to this scene?"}</strong>
        <p id="scene-target">{target?.title}</p>
        <div className="flex justify-end gap-2">
          <button type="button" className="ea-button ea-button--small" onClick={()=>dialog.current?.close()}>{zh?"取消":"Cancel"}</button>
          <button type="button" disabled={disabled} className="ea-button ea-button--primary ea-button--small"
            onClick={()=>{dialog.current?.close();jump(target!.id)}}>{zh?"跳转学习":"Jump to scene"}</button>
        </div>
      </div>
    </dialog>
  </>;
}
