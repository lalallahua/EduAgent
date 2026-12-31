import katex from "katex";
import "katex/dist/katex.min.css";

export function Equation({text}:{text:string}) {
  const html=katex.renderToString(text,{throwOnError:false,strict:false,trust:false,displayMode:true});
  return <span className="min-w-0 max-w-full" dangerouslySetInnerHTML={{__html:html}}/>;
}
