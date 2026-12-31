import { cueAt } from "./timeline";
import { Equation } from "@/app/equation";
import { useLanguage } from "../language";

export type SlideElement = {
  chartRole?:string; seriesIndex?:number; fill?: string; paragraph?: number; id?: string; equation?: boolean; text?: string; type?: string; src?: string;
  x?: number; y?: number; width?: number; height?: number; rotation?: number; fontSize?: number;
  color?: string; fontFamily?: string; bold?: boolean;
};

export type SlideContent = { elements?: SlideElement[]; canvas_background?: string };

function codeTokens(text:string) {
  return text.split(/(\/\/[^\n]*|\b(?:let|var|const|for|function|return|while|if|else|class|import|export|def|from|in|of|new|default|True|False)\b|\b\d+\b)/g)
    .map((word,i)=>i%2===0?word:<span key={i} style={{color:word.startsWith("//")?"#167353":/^\d/.test(word)?"#9e480d":"#5b39af",fontWeight:600}}>{word}</span>);
}

function units(text:string){
  return [...text].reduce((n,c)=>n+(c.charCodeAt(0)>255?1:0.56),0);
}

// Limit reflow to the generated concept layout. Keep imported slides and manual coordinates intact.
function concept(items:SlideElement[]){
  if(items.length!==10 || !items[3]?.fill || items[0].x!==44 || items[3].x!==42 ||
     items.some(el=>el.rotation || el.type!=="text" || el.equation || el.fontFamily==="Consolas"))return;
  const blocks=[5,7,9].map(i=>({name:items[i-1],body:items[i]}));
  if(blocks.some(({body,name},i)=>body.paragraph!==i || !body.text || !name.text ||
      units(body.text)>84 || units(name.text)>14 || body.text.includes("\n")) || units(items[0].text??"")>25)return;
  return blocks;
}

function ArrayGraphic({text,progress}:{text:string;progress:number}){
  const match=text.match(/[\[［]\s*(-?\d+(?:\s*[,，]\s*-?\d+){1,5})\s*[\]］]/);
  if(!match)return null;
  const values=match[1].split(/[,，]/).map(Number);
  if(values.some(n=>Math.abs(n)>999))return null;
  const peak=Math.max(1,...values.map(Math.abs));
  const current=cueAt(progress,values.length);
  const w=300/values.length;
  return <svg viewBox="0 0 300 100" data-testid="array-chart" className="h-[11cqw] w-full" aria-label={match[0]}>
    <path d="M0 50H300" stroke="#729793" strokeDasharray="3 3"/>
    {values.map((v,i)=>{
      const h=Math.abs(v)/peak*30, y=v>=0?50-h:50;
      return <g key={i} opacity={progress===0||i<=current?1:.42}>
        <rect x={w*(i+.18)} y={y} width={w*.64} height={Math.max(1,h)} rx={4} fill={v<0?"#f9bb70":"#54e2bc"}/>
        <text x={w*(i+.5)} y={v>=0?y-6:y+h+15} fontSize={14} fontWeight="bold" fill="#fff" textAnchor="middle">{v}</text>
      </g>
    })}
  </svg>
}

export function Slide({ payload, focus, reference,progress=0 }: {
  payload: SlideContent; progress?:number; focus?: string; reference?: (item: SlideElement) => void;
}) {
  const Tag = reference ? "button" : "div";
  const { t } = useLanguage();
  const items=payload.elements??[];
  const blocks=reference&&concept(items);
  if(blocks){
    const active=blocks.findIndex(b=>b.body.id===focus||b.name.id===focus);
    return <div data-testid="concept-panel" className="relative aspect-video overflow-hidden rounded-xl bg-[#f9fbf8] text-left text-[#102f33] ring-1 ring-teal-900/10 [container-type:inline-size]">
      <div className="absolute inset-0 px-[4cqw] py-[3cqw]">
        <div className="flex h-[7.5cqw] items-start justify-between gap-[2cqw]">
          <button className="slide-element text-left text-[3.4cqw] font-bold leading-tight tracking-tight" onClick={()=>reference(items[0])}>{items[0].text}</button>
          <div aria-hidden className="mt-[1.6cqw] flex gap-[.5cqw]">{blocks.map((b,i)=><span key={i} className="h-[.6cqw] w-[2.4cqw] rounded-full" style={{background:i===active?"#087f6a":"#d2e5df"}}/>)}</div>
        </div>
        <div className="grid h-[42cqw] grid-cols-[.94fr_1.15fr] grid-rows-2 gap-[1.5cqw]">
          {blocks.map(({body,name},i)=>{
            const primary=i===0;
            const chosen=i===active;
            const size=units(body.text!)>(i?65:57)?1.72:2.12;
            return <article key={i} data-active={chosen} className={"relative flex flex-col overflow-hidden rounded-[1.6cqw] border px-[2.3cqw] py-[1.9cqw] "+
              (primary?"row-span-2 border-transparent bg-[#123b3d] text-white":chosen?"border-teal-500 bg-[#edfaf5]":"border-[#d6e6df] bg-white")}>
              <button onClick={()=>reference(name)} className={"slide-element mb-[1cqw] flex items-center gap-[1.1cqw] text-left text-[2.15cqw] font-bold "+(primary?"text-[#9df3d4]":"text-[#08715d]")}>
                <span className="font-mono text-[1.42cqw] font-medium opacity-75">0{i+1}</span>{name.text}
              </button>
              <button onClick={()=>reference(body)} className="slide-element text-left leading-[1.48]" style={{fontSize:size+"cqw"}}>{body.text}</button>
              {primary&&<div className="mt-auto"><ArrayGraphic text={body.text!} progress={chosen?progress:1}/></div>}
              {chosen&&<div data-testid="spoken-progress" className="absolute bottom-0 left-0 h-[.45cqw] bg-teal-400" style={{width:(progress*100)+"%"}}/>}
            </article>
          })}
        </div>
      </div>
    </div>
  }
  return <div style={{backgroundColor:payload.canvas_background}}
      className="relative aspect-video overflow-hidden rounded-xl bg-white ring-1 ring-slate-200 [container-type:inline-size]">
      {payload.elements?.map((item, index) => (
        <Tag key={item.id ?? index} data-code={item.fontFamily==="Consolas"||undefined} {...(reference && {type: "button" as const, onClick: () => reference(item)})}
          className={"slide-element absolute overflow-hidden whitespace-pre-wrap break-words text-left leading-tight focus-visible:outline-emerald-600 " +
            (focus && focus === item.id ? "slide-emphasis" : "")}
          style={{
            backgroundColor: item.fill, left: (item.x ?? 55) / 9.6 + "%", top: (item.y ?? 50 + 70 * index) / 5.4 + "%",
            width: (item.width ?? 850) / 9.6 + "%", height: (item.height ?? 65) / 5.4 + "%",
            transform:"rotate(" + (item.rotation ?? 0) + "deg)",opacity:item.chartRole==="bar"&&item.seriesIndex!==undefined&&item.seriesIndex===items.find(e=>e.id===focus)?.paragraph ? .68+.32*progress : 1, fontSize: (item.fontSize ?? 25) / 9.6 + "cqw",
            color: item.color, fontFamily: item.fontFamily, fontWeight: item.bold ? 700 : undefined,
          }}>
          {item.type === "image" && item.src
            ? <div role="img" aria-label={item.text ?? t("Slide image")} className="h-full bg-contain bg-center bg-no-repeat" style={{ backgroundImage: "url(" + JSON.stringify(item.src) + ")" }} />
            : item.equation ? <Equation text={item.text ?? ""}/> : item.fontFamily==="Consolas" && item.text ? codeTokens(item.text) : item.text}
        </Tag>
      ))}
    </div>;
}
