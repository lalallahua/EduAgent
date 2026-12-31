import { Equation } from "@/app/equation";
import { useLanguage } from "@/app/language";
import { PointerEvent, useRef } from "react";
import theme from "../../../../../../../skills/eduagent-ppt/assets/theme.json";

export type PptTheme = { surface: string; ink: string; accent: string; background: string; white: string; font?: string | null };

export type SlideElement = {
  id: string;
  type: string;
  equation?: boolean; text?: string;
  x: number;
  y: number;
  width: number;
  height: number;
  rotation: number;
  paragraph?: number;
  fill?: string;
  fontSize?: number;
  src?: string;
  color?: string;
  bold?: boolean;
  fontFamily?: string;
};

export function slideElements(elements: Partial<SlideElement>[]): SlideElement[] {
  return elements.map((element, index) => ({
    id: "element-" + index, type: "text", x: 55, y: 50 + 70 * index,
    width: 850, height: 65, rotation: 0, ...element,
  }));
}

type Mode = "drag" | "resize" | "rotate";
type Gesture = { mode: Mode; x: number; y: number; ids: string[]; source: SlideElement[] };

export function SlideCanvas({ elements, sources, palette, background, selected = [], select, change }: {
  elements: SlideElement[];
  sources: string[];
  palette?: PptTheme | null;
  background?: string | null;
  selected?: string[];
  select?: (ids: string[]) => void;
  change?: (elements: SlideElement[]) => void;
}) {
  const { t } = useLanguage();
  const canvas = useRef<HTMLDivElement>(null);
  const gesture = useRef<Gesture | null>(null);
  const editable = Boolean(change && select);
  const { headingSize, fillPaddingX, fillPaddingY, sourceScale, sourceFooter } = theme.canvas;
  const scale = sources.length ? sourceScale : 1;
  const leftInset = 960 * (1 - scale) / 2;

  function point(event: PointerEvent) {
    const rect = canvas.current!.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.x) * 960 / rect.width - leftInset) / scale,
      y: (event.clientY - rect.y) * 540 / rect.height / scale,
    };
  }

  function start(event: PointerEvent, element: SlideElement, mode: Mode) {
    if (!select || !change || event.button !== 0) return;
    event.stopPropagation();
    const toggle = event.shiftKey || event.ctrlKey || event.metaKey;
    if (toggle && selected.includes(element.id)) {
      select(selected.filter((id) => id !== element.id));
      return;
    }
    const ids = mode !== "drag" ? [element.id] : toggle ? [...selected, element.id]
      : selected.includes(element.id) ? selected : [element.id];
    select(ids);
    gesture.current = { mode, ...point(event), ids, source: elements };
    canvas.current!.setPointerCapture(event.pointerId);
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const active = gesture.current;
    if (!active || !change) return;
    const pos = point(event);
    const dx = pos.x - active.x;
    const dy = pos.y - active.y;
    change(active.source.map((element) => {
      if (!active.ids.includes(element.id)) return element;
      if (active.mode === "drag") return { ...element, x: Math.round(element.x + dx), y: Math.round(element.y + dy) };
      if (active.mode === "resize") {
        const angle = element.rotation * Math.PI / 180;
        const width = Math.max(25, Math.round(element.width + dx * Math.cos(angle) + dy * Math.sin(angle)));
        const height = Math.max(20, Math.round(element.height - dx * Math.sin(angle) + dy * Math.cos(angle)));
        return { ...element, width, height };
      }
      const cx = element.x + element.width / 2;
      const cy = element.y + element.height / 2;
      const startAngle = Math.atan2(active.y - cy, active.x - cx);
      const endAngle = Math.atan2(pos.y - cy, pos.x - cx);
      return { ...element, rotation: Math.round(element.rotation + (endAngle - startAngle) * 180 / Math.PI) };
    }));
  }

  return (
    <div ref={canvas} className="relative aspect-video w-full touch-none overflow-hidden rounded-lg shadow-sm ring-1 ring-slate-200 [container-type:inline-size]"
      style={{ backgroundColor: background ?? palette?.background ?? theme.background, color: palette?.ink ?? theme.ink,
        fontFamily: (palette?.font ?? theme.font) + ", " + theme.font + ", sans-serif" }}
      onPointerDown={() => select?.([])} onPointerMove={move}
      onLostPointerCapture={() => { gesture.current = null; }}>
      {elements.map((element) => {
        const active = selected.includes(element.id);
        const size = element.fontSize ?? 25;
        const image = element.type === "image" && element.src;
        const fill = /^#[0-9a-f]{6}$/i.test(element.fill ?? "") ? element.fill : undefined;
        return (
          <div key={element.id} onPointerDown={(event) => start(event, element, "drag")}
            className={"absolute select-none whitespace-pre-wrap [overflow-wrap:anywhere] " +
              (editable ? "cursor-move " : "") + (active ? "outline-2 outline-indigo-500" : "")}
            style={{
              backgroundColor: fill, left: (leftInset + element.x * scale) / 9.6 + "%", top: element.y * scale / 5.4 + "%",
              width: element.width * scale / 9.6 + "%", height: element.height * scale / 5.4 + "%",
              transform: "rotate(" + element.rotation + "deg)",
              fontSize: size * scale / 9.6 + "cqw",
              fontWeight: (element.bold ?? (size >= headingSize)) ? 700 : 400,
              color: element.color,
              fontFamily: element.fontFamily,
              lineHeight: 1.15,
              padding: fill && !image ? fillPaddingY / 9.6 + "cqw " + fillPaddingX / 9.6 + "cqw" : undefined,
            }}>
            <div className="h-full overflow-hidden">
              {image
                ? <div role="img" aria-label={element.text ?? t("Slide image")} className="h-full bg-contain bg-center bg-no-repeat" style={{ backgroundImage: "url(" + JSON.stringify(image) + ")" }} />
                : element.equation ? <Equation text={element.text ?? ""}/> : element.text}
            </div>
            {active && selected.length === 1 && editable && <>
              <button type="button" title={t("Rotate")} aria-label={t("Rotate")} onPointerDown={(event) => start(event, element, "rotate")}
                className="absolute -top-3 left-1/2 size-3 -translate-x-1/2 cursor-grab rounded-full bg-indigo-600" />
              <button type="button" title={t("Resize")} aria-label={t("Resize")} onPointerDown={(event) => start(event, element, "resize")}
                className="absolute -right-1 -bottom-1 size-3 cursor-se-resize rounded-sm bg-indigo-600" />
            </>}
          </div>
        );
      })}
      {sources.length > 0 && <p className="pointer-events-none absolute overflow-hidden [overflow-wrap:anywhere]" style={{
        color: theme.muted, left: sourceFooter.x / 9.6 + "%", top: sourceFooter.y / 5.4 + "%",
        width: sourceFooter.width / 9.6 + "%", height: sourceFooter.height / 5.4 + "%",
        fontSize: sourceFooter.fontSize / 9.6 + "cqw",
      }}>{sources.join(" · ")}</p>}
    </div>
  );
}
