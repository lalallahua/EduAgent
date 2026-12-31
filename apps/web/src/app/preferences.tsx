"use client";

import { createContext, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api } from "@/lib/studio-api";
import { useLanguage } from "./language";
export type Code = "zh-CN" | "en";
export type Preferences = {
  ui: Code; language: Code; speed: number;
  continuous: boolean;
};
export type Identity = { id: string; name: string; email: string; avatar: string|null };
type Account = {user:Identity;updateUser:(user:Identity)=>void;signOut:()=>Promise<void>};
const Space = createContext<Account & {prefs: Preferences; save: (settings: Preferences) => Promise<void>} | null>(null);

export function Avatar({user}:{user:Identity}){
  return <b className="user-avatar" aria-hidden="true" style={user.avatar?{backgroundImage:"url("+user.avatar+")"}:undefined}>
    {!user.avatar && Array.from(user.name)[0]}</b>;
}
export const useProfile = () => useContext(Space)!;
export const Lesson = createContext<{settings: Preferences; update: (patch: Partial<Preferences>) => void} | null>(null);
export const useLesson = () => useContext(Lesson)!;

export function ProfileProvider({ user, children,updateUser,signOut }: Account & {children: ReactNode}) {
  const {locale, changeLocale, t} = useLanguage();
  const [prefs, setPrefs] = useState<Preferences>();
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<Preferences | null>("/study/preferences").then(async data => {
      if (!active) return;
      const initial=data??{ui:locale,language:locale,speed:1,continuous:true};
      if (!data) await api("/study/preferences","PUT",initial);
      if(active){ changeLocale(initial.ui);setPrefs(initial) }
    }).catch(e=>setError(e.message));
    return () => {active=false};
  }, [user.id, changeLocale, locale]);
  async function save(settings: Preferences) {
    await api("/study/preferences","PUT",settings);
    setPrefs(settings);
    changeLocale(settings.ui);
  }
  if (!prefs) return <p className="ea-page" role="status">{error || t("Loading…")}</p>;
  return <Space.Provider value={{user,prefs,save,updateUser,signOut}}>{children}</Space.Provider>;
}

export function LanguageField({value, change}: {value:Code; change:(value:Code)=>void}) {
  return <select className="ea-input" value={value} onChange={e=>change(e.target.value as Code)}>
    <option value="zh-CN">中文</option><option value="en">English</option>
  </select>;
}
