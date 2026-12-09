import type { Box } from "@/api/types";

export type RectLike = {
  left: number;
  top: number;
  width: number;
  height: number;
};

/**
 * Convert a browser/client coordinate to a PDF point on the reference page.
 *
 * The scale derives from the rendered image dimensions, never from an assumed
 * 1:1 display scale. The result is in PDF points (top-left origin, y down).
 */
export function cssToPt(
  clientX: number,
  clientY: number,
  rect: RectLike,
  naturalWidth: number,
  naturalHeight: number,
  dpi: number,
): [number, number] {
  if (!rect.width || !rect.height || !naturalWidth || !naturalHeight) return [0, 0];
  const sx = naturalWidth / rect.width;
  const sy = naturalHeight / rect.height;
  return [
    (clientX - rect.left) * sx * (72 / dpi),
    (clientY - rect.top) * sy * (72 / dpi),
  ];
}

/** Convert PDF points to CSS coordinates relative to the displayed image. */
export function ptToCss(
  x: number,
  y: number,
  rect: RectLike,
  naturalWidth: number,
  naturalHeight: number,
  dpi: number,
): [number, number] {
  if (!rect.width || !rect.height || !naturalWidth || !naturalHeight) return [0, 0];
  const sx = naturalWidth / rect.width;
  const sy = naturalHeight / rect.height;
  return [x * (dpi / 72) / sx, y * (dpi / 72) / sy];
}

export function normalizeBox(box: number[]): Box {
  const x0 = Number(box[0] ?? 0);
  const y0 = Number(box[1] ?? 0);
  const x1 = Number(box[2] ?? 0);
  const y1 = Number(box[3] ?? 0);
  return [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)];
}

export function boxFromDrag(start: [number, number], current: [number, number]): Box {
  return normalizeBox([start[0], start[1], current[0], current[1]]);
}

export function clampBox(box: number[], widthPt: number, heightPt: number): Box {
  const [x0, y0, x1, y1] = normalizeBox(box);
  return [
    Math.max(0, Math.min(widthPt, x0)),
    Math.max(0, Math.min(heightPt, y0)),
    Math.max(0, Math.min(widthPt, x1)),
    Math.max(0, Math.min(heightPt, y1)),
  ];
}

export function pointInBox(point: [number, number], box: number[]): boolean {
  if (!Array.isArray(box) || box.length !== 4) return false;
  const x0 = Math.min(box[0], box[2]);
  const x1 = Math.max(box[0], box[2]);
  const y0 = Math.min(box[1], box[3]);
  const y1 = Math.max(box[1], box[3]);
  return point[0] >= x0 && point[0] <= x1 && point[1] >= y0 && point[1] <= y1;
}

export function boxWidth(box: number[]): number {
  return Math.abs((box[2] ?? 0) - (box[0] ?? 0));
}

export function boxHeight(box: number[]): number {
  return Math.abs((box[3] ?? 0) - (box[1] ?? 0));
}

export function boxLabel(box: number[] | null | undefined): string {
  if (!Array.isArray(box) || box.length !== 4) return "—";
  return box.map((value) => Number(value).toFixed(1)).join(", ");
}
