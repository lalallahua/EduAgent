import type { ReactNode } from "react";

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <header className="ea-page-head">
    <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    {actions && <div className="ea-page-actions">{actions}</div>}
  </header>;
}

export function PanelHeading({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <div className="ea-panel-head">
    <div><h2>{title}</h2>{description && <p>{description}</p>}</div>
    {actions}
  </div>;
}

export function Feedback({ state, title, detail, action }: {
  state: "loading" | "empty" | "error" | "success";
  title: string;
  detail?: string;
  action?: ReactNode;
}) {
  return <div className="ea-feedback" data-state={state} role={state === "error" ? "alert" : "status"}>
    {state === "loading" && <span className="ea-spinner" aria-hidden="true" />}
    <div className="ea-feedback__copy"><strong>{title}</strong>{detail && <p>{detail}</p>}</div>
    {action}
  </div>;
}

export function StatusPill({ state, children }: { state: string; children: ReactNode }) {
  const colors: Record<string, string> = {
    published: "success", ready: "success", success: "success", succeeded: "success",
    processing: "info", queued: "info", running: "info",
    draft: "warning", uploaded: "warning", partial: "warning", failed: "danger", cancelled: "danger",
  };
  return <span className="ea-pill" data-tone={colors[state]}>{children}</span>;
}

export function LanguageSelect({ value, label, onChange, compact }: {
  value: string;
  label: string;
  onChange: (value: string) => void;
  compact?: boolean;
}) {
  return <label className="ea-language">
    <span className={compact ? "sr-only" : undefined}>{label}</span>
    <select className="ea-input" value={value} onChange={event => onChange(event.target.value)}>
      <option value="zh-CN" lang="zh-CN">中文</option>
      <option value="en" lang="en">English</option>
    </select>
  </label>;
}
