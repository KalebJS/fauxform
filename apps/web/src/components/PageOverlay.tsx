import { useCallback, useEffect, useLayoutEffect, useRef } from "react";

import type { Box } from "@/api/types";

export type OverlayItem = {
  box: Box;
  label: string;
  color: string;
};

type PageOverlayProps = {
  src: string;
  items: OverlayItem[];
  widthPt: number;
  heightPt: number;
  selected?: number;
  showBoxes?: boolean;
  showLabels?: boolean;
  alt?: string;
};

export function PageOverlay({
  src,
  items,
  widthPt,
  heightPt,
  selected = -1,
  showBoxes = true,
  showLabels = true,
  alt = "Page",
}: PageOverlayProps) {
  const wrapperRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const draw = useCallback(() => {
    const wrapper = wrapperRef.current;
    const canvas = canvasRef.current;
    if (!wrapper || !canvas) return;
    const width = wrapper.clientWidth;
    const height = wrapper.clientHeight;
    if (!width || !height) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    const context = canvas.getContext("2d");
    if (!context) return;
    context.setTransform(dpr, 0, 0, dpr, 0, 0);
    context.clearRect(0, 0, width, height);
    if (!showBoxes && !showLabels) return;
    const sx = width / (widthPt || 612);
    const sy = height / (heightPt || 792);
    items.forEach((item, index) => {
      const active = index === selected;
      const x = Math.min(item.box[0], item.box[2]) * sx;
      const y = Math.min(item.box[1], item.box[3]) * sy;
      const boxWidth = Math.max(1, Math.abs(item.box[2] - item.box[0]) * sx);
      const boxHeight = Math.max(1, Math.abs(item.box[3] - item.box[1]) * sy);
      if (showBoxes) {
        context.lineWidth = active ? 4 : 2;
        context.strokeStyle = item.color;
        context.fillStyle = active ? "rgba(37,99,235,0.18)" : "rgba(255,255,255,0.05)";
        context.fillRect(x, y, boxWidth, boxHeight);
        context.strokeRect(x, y, boxWidth, boxHeight);
      }
      if (showLabels) {
        context.font = "11px ui-sans-serif, system-ui, sans-serif";
        const textWidth = context.measureText(item.label).width;
        const labelWidth = textWidth + 8;
        const labelHeight = 15;
        const labelX = Math.max(0, Math.min(width - labelWidth, x));
        const labelY = y - labelHeight >= 0 ? y - labelHeight : y + boxHeight;
        context.fillStyle = "rgba(255,255,255,0.92)";
        context.fillRect(labelX, labelY, labelWidth, labelHeight);
        context.strokeStyle = item.color;
        context.lineWidth = 1;
        context.strokeRect(labelX, labelY, labelWidth, labelHeight);
        context.fillStyle = item.color;
        context.fillText(item.label, labelX + 4, labelY + 11);
      }
    });
  }, [heightPt, items, selected, showBoxes, showLabels, widthPt]);

  useLayoutEffect(() => {
    draw();
    const wrapper = wrapperRef.current;
    if (!wrapper) return;
    const observer = new ResizeObserver(draw);
    observer.observe(wrapper);
    return () => observer.disconnect();
  }, [draw]);

  useEffect(() => {
    const image = wrapperRef.current?.querySelector("img");
    if (image?.complete) draw();
  }, [draw, src]);

  return (
    <div ref={wrapperRef} className="relative bg-slate-50">
      {src ? (
        <>
          <img src={src} alt={alt} className="block w-full" onLoad={draw} />
          <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 h-full w-full" />
        </>
      ) : (
        <div className="flex min-h-40 items-center justify-center px-4 text-center text-xs text-muted">
          No page image
        </div>
      )}
    </div>
  );
}
