import { useEffect, useState } from "react";

type Frame = {i:number; value:number; left?:number; right?:number; values:number[]};
type Curve = {formula:string;x:string;y:string;parameter:string;b:number;initial:number;series:number[][]};
export type TraceSpec = {activity:"trace_lab";curve?:Curve; mode:string; values:number[]; frames:Frame[]};

export function TraceLab({spec,title,zh,busy,initial,initialParameter,onStep,ask,submit}:{
  initialParameter?:number; onStep:(n:number,parameter?:number)=>void; spec:TraceSpec; title:string; zh:boolean; busy:boolean; initial?:number;
  ask:(text:string,state:Record<string,unknown>)=>void; submit:(state:Record<string,unknown>)=>void;
}) {
  const {mode,frames,values,curve} = spec;
  const [parameter,setParameter]=useState(initialParameter??curve?.initial??1);
  const ys=curve?.series[parameter-1];
  const [step,setStep] = useState(initial ?? 0);
  const [auto,play] = useState(false);
  const [prediction,guess] = useState("");
  useEffect(()=>onStep(step,parameter),[step,onStep,parameter]);
  const end = step === frames.length;
  const before = frames[step-1];
  const current = frames[Math.min(step,frames.length-1)];
  const numbers = before?.values ?? values;
  const metric = curve?.y ?? ({sum:zh?"累加和":"Sum",maximum:zh?"当前最大值":"Maximum",
    binary:zh?"中点元素":"Midpoint value",sort:zh?"比较后右侧的值":"Right value after comparison"} as Record<string,string>)[mode];
  const state = {mode,step,parameter,values:numbers,previous:ys?.[step-1]??before?.value,index:current.i,
    left:current.left,right:current.right,target:mode==="binary"?values.at(-2):undefined};
  useEffect(()=>{
    if(!auto || end || busy)return;
    const timer = setTimeout(()=>setStep(n=>n+1),1100);
    return ()=>clearTimeout(timer);
  },[step,end,auto,busy]);
  function move(n:number){ play(false); guess(""); setStep(n); }
  return <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm" data-testid="trace-lab">
    <div className="flex items-center justify-between gap-4 px-6 py-4">
      <div><p className="text-xs font-bold tracking-widest text-teal-700">{zh?"交互实验":"INTERACTIVE LAB"}</p>
        <h2 className="mt-1 text-xl font-semibold">{title}</h2></div>
      <span className="rounded-full bg-teal-50 px-4 py-1 font-mono text-teal-800">{step} / {frames.length}</span>
    </div>
    {curve && ys ? <>
      <div className="bg-[#102b39] px-5 py-4 text-teal-50">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <strong className="font-mono text-lg">{curve.formula.replace("+ b",curve.b<0?"− "+Math.abs(curve.b):"+ "+curve.b)}</strong>
          <span>{step>0?curve.x+" = "+values[step-1]+"   ·   ":""}{metric} = <b className="text-xl text-teal-300">{ys[step-1]??"—"}</b></span>
        </div>
        <Plot values={values} ys={ys} step={step} curve={curve}/>
        <div className="flex items-center gap-4 text-sm">
          <label htmlFor="coefficient">{curve.parameter} = <b className="text-amber-300">{parameter}</b></label>
          <input id="coefficient" className="min-w-0 flex-1 accent-teal-400" type="range" min="1" max="8"
             disabled={busy} value={parameter} onChange={e=>{move(step);setParameter(Number(e.target.value))}}/>
          <span>{zh?"改变参数，比较同一输入":"Compare at the same input"}</span>
        </div>
      </div></> : <div className="bg-[#102b39] px-5 pt-5 pb-4 text-white" style={{backgroundImage:"radial-gradient(#295060 1px, transparent 1px)",backgroundSize:"18px 18px"}}>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <span className="rounded-md bg-[#204353] px-3 py-2 font-mono">{mode==="binary"?"target = "+values.at(-2)+"   ["+current.left+", "+current.right+"]":
          mode==="sum"?"sum += a[i]":mode==="sort"?"swap if a[i-1] > a[i]":"max = max(max, a[i])"}</span>
        <span>{metric} <strong className="ml-2 text-2xl text-teal-200">{before?.value ?? (mode==="sum"?0:"—")}</strong></span>
      </div>
      <div className="mx-auto flex h-56 max-w-3xl items-end gap-2 pt-8">
        {numbers.map((v,i)=>{
          const focus=!end && (current.i===i || (mode==="sort" && i===current.i-1));
          const excluded=i<(current.left??0)||i>(current.right??numbers.length);
          return <div key={i} className="flex h-full min-w-0 flex-1 flex-col justify-end gap-1 text-center font-mono">
            <b className={focus?"text-amber-200":"text-slate-100"}>{v}</b>
            <div className={"rounded-t-md transition-all duration-500 "+(excluded?"bg-slate-600":focus?"bg-amber-300":"bg-teal-400")}
              style={{height:(v/Math.max(...values)*66+5)+"%"}}/>
            <span className="text-xs text-slate-300">{i}</span></div>
        })}
      </div>
    </div>}
    <div className="space-y-4 p-5">
      <input className="w-full accent-teal-700" aria-label={zh?"步骤":"Step"} type="range" min={0} max={frames.length} value={step} onChange={e=>move(Number(e.target.value))}/>
      <div className="flex flex-wrap gap-2 text-sm">
        <button className="rounded-lg bg-teal-800 px-4 py-2 text-white" onClick={()=>{if(end)move(0); else {guess("");play(!auto)}}}>
          {end?(zh?"重置":"Reset"):auto?(zh?"暂停":"Pause"):(zh?"自动演示":"Play")}</button>
        <button className="rounded-lg border px-3 disabled:opacity-40" disabled={!step} onClick={()=>move(step-1)}>{zh?"上一步":"Back"}</button>
        <button className="rounded-lg border px-3 disabled:opacity-40" disabled={end} onClick={()=>move(step+1)}>{zh?"下一步":"Step"}</button>
        <button disabled={busy} className="ml-auto font-medium text-teal-800" onClick={()=>{play(false);ask(zh?"请解释实验当前状态，先不要透露下一步结果。":"Explain this state without revealing the next step.",state)}}>
          {zh?"请老师讲这一步":"Explain this step"} ↗</button>
      </div>
      {end?<p>{zh?"演示结束。回到任意一步，预测下一次变化。":"Rewind to predict a transition."}</p>:
        <form className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-50 p-4" onSubmit={e=>{e.preventDefault();submit({...state,prediction:Number(prediction)})}}>
          <label className="flex-1 text-sm font-medium" htmlFor="prediction">{curve&&curve.x+" = "+values[step]+"   ·   "}{zh?"预测下一步的"+metric:"Predict the next "+metric}</label>
          <input id="prediction" step="any" type="number" required disabled={auto||busy} className="w-24 rounded-lg border bg-white p-2" value={prediction} onChange={e=>guess(e.target.value)}/>
          <button disabled={busy||auto||!prediction} className="rounded-lg bg-slate-800 px-4 py-2 text-sm text-white disabled:opacity-45">{zh?"验证预测":"Check"}</button>
        </form>}
    </div>
  </section>
}

function Plot({values,ys,step,curve}:{values:number[];ys:number[];step:number;curve:Curve}){
  const yMin=Math.min(0,...curve.series.flat()),yMax=Math.max(1,...curve.series.flat());
  const x=(i:number)=>86+values[i]/values[values.length-1]*532;
  const y=(n:number)=>214-170*(n-yMin)/(yMax-yMin);
  const points=(row:number[])=>row.slice(0,step).map((n,i)=>x(i)+","+y(n)).join(" ");
  return <svg data-testid="curve" viewBox="0 0 680 260" className="mx-auto max-h-80 w-full" aria-label={curve.formula}>
    {[0,.25,.5,.75,1].map(k=>{
      const v=yMin+(yMax-yMin)*k;
      return <g key={k}><path d={"M86 "+y(v)+"h540"} stroke="#325565" strokeDasharray="4 5"/>
        <text x={75} y={y(v)+4} textAnchor="end" fill="#b1ced8" fontSize={13}>{Number(v.toFixed(2))}</text></g>
    })}
    <text x="86" y="22" fill="#a2ece1">{curve.y}</text>
    <text x="665" y="254" textAnchor="end" fill="#a2ece1">{curve.x}</text>
    <path d={"M86 36V214 M86 "+y(0)+"H630"} fill="none" stroke="#7eb2be"/>
    {values.map((v,i)=><text key={i} x={x(i)} y={233+(i%2)*14} textAnchor="middle" fill={i===step?"#ffd369":"#b1ced8"} fontSize="13">{v}</text>)}
    {step<values.length&&<path d={"M"+x(step)+" 36V214"} stroke="#ffd369" strokeDasharray="5 5"/>}
    <polyline points={points(curve.series[curve.initial-1])} stroke="#83a8b9" strokeDasharray="6 4" fill="none" strokeWidth="2"/>
    <polyline points={points(ys)} stroke="#21d9c4" fill="none" strokeWidth="3"/>
    {ys.slice(0,step).map((v,i)=><circle key={i} cx={x(i)} cy={y(v)} r={i===step-1?6:4} fill={i===step-1?"#ffd369":"#21d9c4"} />)}
  </svg>
}
