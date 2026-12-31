import Link from "next/link";
import { useLanguage } from "../language";
import { useData } from "../space";

export type Turn = {id:string; title?:string;run?:{model:string;tokens:number;ms:number;steps:string[]}; question:string; answer:string; thread:string; saved:boolean; created_at:string;
  citations:{title:string;number:number;kind:string;page_no?:number;version_id?:string;scene_id?:string;text:string}[]};
export function SavedAnswers(){
  const {data,error}=useData<Turn[]>("/knowledge/turns");
  const {t}=useLanguage();
  return <section className="ea-panel ea-panel-body"><h2>{t("Saved answers")}</h2>
    {error&&<p>{error}</p>}
    {data?.filter(turn=>turn.saved).map(turn=><Link href={"/knowledge?thread="+turn.thread+"#turn-"+turn.id} key={turn.id} className="note-card block">
      <strong>{turn.question}</strong><p className="line-clamp-2">{turn.answer}</p></Link>)}
  </section>;
}