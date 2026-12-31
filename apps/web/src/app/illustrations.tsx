import {useId} from "react";
export function Wordmark() {
  return <span className="brand-word">
    <svg viewBox="0 0 40 40" aria-hidden="true"><path d="M19 20C8 20 4 13 4 6c10 0 16 3 15 14Z" fill="#19c282"/><path d="M21 17C20 7 27 2 37 3c0 9-6 15-16 14Z" fill="#91de39"/><path d="M2 20q10-1 17 5v13Q10 32 2 33Zm36 0q-10-1-17 5v13q9-6 17-5Z" fill="#078762"/></svg>
    <span>Edu<span>Agent</span></span>
  </span>;
}

export function Arrow() {
  return <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 12h16m-6-6 6 6-6 6" />
  </svg>;
}

export function SproutBot() {
  return <svg viewBox="0 0 232 156" className="sprout-bot" aria-hidden="true">
    <defs>
      <linearGradient id="shell" x2=".15" y2="1">
        <stop stopColor="#fff"/><stop offset=".62" stopColor="#faffff"/><stop offset="1" stopColor="#c2e6e1"/>
      </linearGradient>
      <linearGradient id="visor" x2=".75" y2="1">
        <stop stopColor="#365666"/><stop offset=".58" stopColor="#183446"/><stop offset="1" stopColor="#102d39"/>
      </linearGradient>
      <linearGradient id="leaf" x2=".25" y2="1">
        <stop stopColor="#c7ff4c"/><stop offset="1" stopColor="#36cf68"/>
      </linearGradient>
      <linearGradient id="muffs" x2="0" y2="1">
        <stop stopColor="#88f9c7"/><stop offset=".8" stopColor="#1ac493"/><stop offset="1" stopColor="#12a382"/>
      </linearGradient>
      <linearGradient id="mitt" x2="0" y2="1">
        <stop stopColor="white"/><stop offset=".67" stopColor="#f6fffc"/><stop offset="1" stopColor="#c5e9df"/>
      </linearGradient>
      <path id="spark" d="M0-12Q2-2 10 0 2 2 0 12-2 2-10 0-2-2 0-12"/>
      <g id="hand">
        <ellipse cy="6" rx="21" ry="8" fill="#178361" opacity=".11"/>
        <path d="M-20 1c0-13 8-20 20-20s20 7 20 20v3c0 7-6 11-13 9-3 5-12 5-15 0-9 2-13-3-12-12Z"
          stroke="#a5d6ca" strokeWidth="1.5" fill="url(#mitt)" />
        <path d="M-8 13V5M7 13V5" stroke="#b9e2da" strokeWidth="2.5" strokeLinecap="round"/>
      </g>
    </defs>
    <use href="#spark" x="28" y="60" fill="#ffc13d"/>
    <use href="#spark" transform="translate(203 88) scale(.65)" fill="#2cd6a2"/>
    <use href="#spark" transform="translate(186 30) scale(.76)" fill="#ffbc36"/>
    <circle cx="42" cy="37" r="3" fill="#72dfae"/>
    <g transform="rotate(-6 116 102)">
      <path d="M117 49Q115 27 126 18" fill="none" stroke="#23af6a" strokeLinecap="round" strokeWidth="6"/>
      <path d="M117 31C93 35 84 19 84 9c18-2 31 5 33 22Z" fill="url(#leaf)" stroke="#57c766" strokeWidth="1.6"/>
      <path d="M118 28C120 8 142 3 156 7c-2 17-19 28-38 21Z" fill="url(#leaf)" stroke="#53c85d" strokeWidth="1.6"/>
      <path d="M123 24q9-9 22-11M110 26l-14-9" stroke="#f2ffbf" opacity=".8" fill="none" strokeWidth="3" strokeLinecap="round"/>
      <rect x="36" y="75" width="160" height="44" rx="15" fill="url(#muffs)" stroke="#08a986" strokeWidth="2"/>
      <path d="M42 96v-6q0-6 5-8m141 10q1-7-5-10" stroke="#bfffe9" strokeWidth="3" fill="none" strokeLinecap="round"/>
      <rect x="49" y="39" width="134" height="97" rx="45" fill="url(#shell)" stroke="#acdcd2" strokeWidth="2"/>
      <path d="M69 65q8-17 34-19" fill="none" stroke="white" strokeWidth="6" strokeLinecap="round"/>
      <rect x="60" y="55" width="112" height="69" rx="32" fill="url(#visor)" stroke="#c7e8e4" strokeWidth="3"/>
      <path d="M72 77q6-13 25-14" fill="none" stroke="#78929c" opacity=".5" strokeWidth="3" strokeLinecap="round"/>
      <g className="bot-eyes" fill="#76ffe0">
        <rect x="87" y="76" width="12" height="21" rx="6"/>
        <rect x="133" y="76" width="12" height="21" rx="6"/>
        <path d="M91 82v2m46-2v2" stroke="white" strokeWidth="3.5" strokeLinecap="round"/>
      </g>
      <path d="M108 97q7 10 16 0" stroke="#84ffe4" strokeWidth="3.7" strokeLinecap="round" fill="none"/>
      <g fill="#ff9f9e"><ellipse cx="81" cy="101" rx="7" ry="3.5"/><ellipse cx="151" cy="101" rx="7" ry="3.5"/></g>
    </g>
    <use href="#hand" x="62" y="134"/>
    <use href="#hand" x="169" y="134"/>
  </svg>;
}

export function CourseArt({study=false}:{study?:boolean}) {
  const id=useId();
  return <svg className="course-art" viewBox="0 0 224 180" aria-hidden="true">
    <defs>
      <linearGradient id={id} x2="1" y2="1"><stop stopColor="white"/><stop offset="1" stopColor={study?"#ffe2ac":"#b4f1dc"}/></linearGradient>
    </defs>
    <ellipse cx="114" cy="151" rx="80" ry="11" opacity=".08" fill="currentColor"/>
    {study?<g transform="rotate(-10 108 92)">
      {["#e49949","#fffaf1","#f5b663"].map((fill,i)=><g key={i} transform={"translate(0 "+(42-i*18)+")"}>
        <path d="M27 71 143 41 193 72 80 108 27 83Z" fill={fill} stroke="#be7830"/>
        <path d="M80 97 193 62V73L80 109Z" fill="#fffbef" stroke="#eac998"/>
        <path d="M27 71 140 36 193 62 80 97Z" fill={i===2?"url(#"+id+")":fill} stroke="#e7ab67"/>
      </g>)}
      <path d="m67 65 67-20m-58 26 39-12" stroke="#d7a56c" strokeWidth="4" strokeLinecap="round"/>
      <path d="m145 83 16 12v22l-8-5-8 10V83" fill="#b66330"/>
    </g>:<g transform="rotate(-13 111 90)">
      <rect x="47" y="27" width="120" height="120" rx="12" fill="#43c99f"/>
      <rect x="52" y="21" width="120" height="120" rx="12" fill={"url(#"+id+")"} stroke="#81d5bc"/>
      <path d="M70 45h64M70 58h82M70 71h48" stroke="#74c9ac" strokeWidth="6" strokeLinecap="round"/>
      <path d="M70 119v-20h13v20zm22 0V87h13v32zm22 0v-12h13v12z" fill="#15ad83"/>
      <path d="m130 133 4-23 56-57q10-6 15 11l-55 59Z" fill="#0c9474"/>
      <path d="m130 133 4-23 16 13Z" fill="#e9c68c"/>
      <path d="m130 133 2-9 6 5Z" fill="#133e35"/>
    </g>}
  </svg>;
}

export function TutorFace({style}:{style:string}) {
  const id=useId();
  const woman=style==="guided", scholar=style==="socratic";
  const coat=woman?"#50947e":scholar?"#445873":"#ce874e";
  const hair=woman?"#342834":scholar?"#4c4c56":"#53362c";
  return <svg aria-hidden="true" viewBox="0 0 100 100" className="tutor-face">
    <defs>
      <radialGradient id={id+"skin"} cx=".36" cy=".32" r=".8"><stop stopColor="#ffe8cd"/><stop offset=".72" stopColor="#edb497"/><stop offset="1" stopColor="#bc806c"/></radialGradient>
      <linearGradient id={id+"jacket"} x2=".85" y2="1"><stop stopColor={coat}/><stop offset="1" stopColor={scholar?"#15263d":woman?"#235749":"#985236"}/></linearGradient>
      <linearGradient id={id+"hair"} x2=".5" y2="1"><stop stopColor={scholar?"#87858b":"#725444"}/><stop offset="1" stopColor={hair}/></linearGradient>
    </defs>
    <rect width="100" height="100" rx="50" fill={woman?"#d6efe7":scholar?"#e1e7f3":"#ffebd3"}/>
    {woman&&<path d="M20 72Q25 58 23 35C25 2 71 2 77 36L82 75Q68 83 20 72" fill={hair}/>}
    <path d="M7 102Q11 82 31 77L42 71H58L69 77Q89 81 93 102" fill={"url(#"+id+"jacket)"}/>
    <path d="M39 64V75L50 96L61 75V64" fill="#d99b80"/>
    <path d={scholar?"M35 73Q50 77 65 73V100H35Z":"M30 78 40 71 50 83 60 71 70 78 60 101H40Z"} fill={scholar?"#172e3c":"#fffaf0"}/>
    <path d="M39 73 29 78 36 84 30 86 43 100H47ZM61 73 71 78 64 84 70 86 57 100H53Z" fill={coat}/>
    <g fill="#e0a78d"><ellipse cx="26" cy="46" rx="5" ry="8"/><ellipse cx="74" cy="46" rx="5" ry="8"/></g>
    <path d="M26 38Q26 12 50 12T74 38L71 55Q68 67 53 72H47Q32 67 29 55Z" fill={"url(#"+id+"skin)"}/>
    <path fill={"url(#"+id+"hair)"} d={woman?"M24 56C14 22 35 5 50 10 73 5 87 31 76 58L70 38Q60 35 55 23Q47 34 31 35Z":scholar?
      "M26 49 21 27Q18 10 44 10Q60 4 73 17Q84 24 73 48L69 28Q55 33 34 25L29 33Z":
      "M25 48Q24 38 20 33Q14 27 23 22Q19 10 35 13Q43 1 56 10Q75 5 72 17Q88 20 74 46L68 30Q60 32 59 25Q44 34 31 31Z"}/>
    <g fill="none" stroke={hair} strokeWidth="2" strokeLinecap="round"><path d="M33 38q6-3 11-1m12 0q6-2 11 1"/></g>
    {[39,61].map(x=><g key={x}><ellipse cx={x} cy="44" rx="2.25" ry="2.9" fill="#342937"/><circle cx={x-.65} cy="43" r=".75" fill="white"/></g>)}
    {scholar&&<g fill="none" stroke="#273742" strokeWidth="1.7"><circle cx="39" cy="45" r="9"/><circle cx="61" cy="45" r="9"/><path d="M48 44h4M30 44l-5-2M70 44l5-2"/></g>}
    <path d="m50 45-2 7 4 1" stroke="#c98971" fill="none" strokeLinecap="round"/>
    <path d={style==="examples"?"M41 57q9 11 18 0-8 2-18 0":"M43 58q7 5 14 0"} fill={style==="examples"?"#fff":"none"} stroke="#a65f55" strokeWidth="1.5" strokeLinecap="round"/>
  </svg>;
}
