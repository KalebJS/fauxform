import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { Maximize2, Minus, Plus, Square, Tags } from "lucide-react";

import type { Box, FieldConfig } from "@/api/types";
import { Button } from "@/components/ui";
import { boxFromDrag, clampBox, cssToPt, pointInBox, ptToCss } from "@/lib/coords";
import { kindColor } from "@/lib/format";

export type CanvasField = {
  index: number;
  field: FieldConfig;
};

type DragState = {
  mode: "new" | "move" | "resize";
  index: number;
  start: [number, number];
  original: number[];
};

type PageCanvasProps = {
  src: string;
  dpi: number;
  fields: CanvasField[];
  selected: number;
  disabled?: boolean;
  onSelect: (index: number) => void;
  onCreate: (box: Box) => void;
  onUpdate: (index: number, box: Box) => void;
  onReadout: (box: Box | null) => void;
  emptyMessage?: string;
  /** Selection/label accent; parse regions use a distinct color from fields. */
  accentColor?: string;
};

function validBox(box: unknown): box is number[] {
  return Array.isArray(box) && box.length === 4 && box.every((value) => Number.isFinite(Number(value)));
}

function drawField(
  context: CanvasRenderingContext2D,
  field: FieldConfig,
  selected: boolean,
  showLabels: boolean,
  width: number,
  height: number,
  naturalWidth: number,
  naturalHeight: number,
  dpi: number,
  accent: string,
) {
  if (!validBox(field.box)) return;
  const rect = { left: 0, top: 0, width, height };
  const [x0, y0] = ptToCss(field.box[0], field.box[1], rect, naturalWidth, naturalHeight, dpi);
  const [x1, y1] = ptToCss(field.box[2], field.box[3], rect, naturalWidth, naturalHeight, dpi);
  const x = Math.min(x0, x1);
  const y = Math.min(y0, y1);
  const boxWidth = Math.max(1, Math.abs(x1 - x0));
  const boxHeight = Math.max(1, Math.abs(y1 - y0));
  const color = selected ? accent : kindColor(field.kind);

  context.save();
  context.lineWidth = selected ? 2.5 : 1.5;
  context.strokeStyle = color;
  context.fillStyle = selected ? `${accent}1f` : "rgba(255,255,255,0.04)";
  context.setLineDash(selected ? [] : [5, 3]);
  context.fillRect(x, y, boxWidth, boxHeight);
  context.strokeRect(x, y, boxWidth, boxHeight);

  if (selected) {
    context.setLineDash([]);
    context.fillStyle = accent;
    context.fillRect(x + boxWidth - 5, y + boxHeight - 5, 10, 10);

    const search = field.anchor?.search;
    if (Array.isArray(search) && search.length === 4) {
      const [sx, sy] = ptToCss(search[0], search[1], rect, naturalWidth, naturalHeight, dpi);
      const [sx1, sy1] = ptToCss(
        search[0] + search[2],
        search[1] + search[3],
        rect,
        naturalWidth,
        naturalHeight,
        dpi,
      );
      context.strokeStyle = "#94a3b8";
      context.lineWidth = 1;
      context.setLineDash([3, 3]);
      context.strokeRect(sx, sy, Math.max(1, sx1 - sx), Math.max(1, sy1 - sy));
    }
  }

  if (showLabels) {
    const label = field.name || "field";
    context.font = "11px ui-sans-serif, system-ui, sans-serif";
    const textWidth = context.measureText(label).width;
    const labelWidth = textWidth + 8;
    const labelHeight = 15;
    const labelX = Math.max(0, Math.min(width - labelWidth, x));
    const labelY = y - labelHeight >= 0 ? y - labelHeight : y + boxHeight;
    context.fillStyle = "rgba(255,255,255,0.92)";
    context.fillRect(labelX, labelY, labelWidth, labelHeight);
    context.strokeStyle = color;
    context.lineWidth = 1;
    context.setLineDash([]);
    context.strokeRect(labelX, labelY, labelWidth, labelHeight);
    context.fillStyle = color;
    context.fillText(label, labelX + 4, labelY + 11);
  }
  context.restore();
}

export function PageCanvas({
  src,
  dpi,
  fields,
  selected,
  disabled = false,
  onSelect,
  onCreate,
  onUpdate,
  onReadout,
  emptyMessage = "Choose a reference PDF to start annotating.",
  accentColor = "#2563eb",
}: PageCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const imageRef = useRef<HTMLImageElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<DragState | null>(null);
  const tempRef = useRef<Box | null>(null);
  const cancelledRef = useRef(false);

  const [natural, setNatural] = useState({ width: 0, height: 0 });
  const [zoom, setZoom] = useState<"fit" | number>("fit");
  const [fitScale, setFitScale] = useState(1);
  const [showLabels, setShowLabels] = useState(true);
  const [temp, setTemp] = useState<Box | null>(null);
  const [imageError, setImageError] = useState(false);

  const scale = zoom === "fit" ? fitScale : zoom;
  const displayWidth = Math.max(1, Math.round(natural.width * scale));
  const displayHeight = Math.max(1, Math.round(natural.height * scale));

  const pageWidthPt = natural.width > 0 ? (natural.width * 72) / dpi : 612;
  const pageHeightPt = natural.height > 0 ? (natural.height * 72) / dpi : 792;

  useEffect(() => {
    setNatural({ width: 0, height: 0 });
    setImageError(false);
    setTemp(null);
  }, [src, dpi]);

  useLayoutEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const update = () => {
      const available = container.clientWidth - 24;
      if (natural.width > 0 && available > 0) {
        setFitScale(Math.max(0.05, available / natural.width));
      }
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(container);
    return () => observer.disconnect();
  }, [natural.width]);

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !natural.width || !natural.height) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(displayWidth * dpr);
    canvas.height = Math.round(displayHeight * dpr);
    canvas.style.width = `${displayWidth}px`;
    canvas.style.height = `${displayHeight}px`;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.setTransform(dpr, 0, 0, dpr, 0, 0);
    context.clearRect(0, 0, displayWidth, displayHeight);
    for (const item of fields) {
      drawField(
        context,
        item.field,
        item.index === selected,
        showLabels,
        displayWidth,
        displayHeight,
        natural.width,
        natural.height,
        dpi,
        accentColor,
      );
    }
    if (temp) {
      const rect = { left: 0, top: 0, width: displayWidth, height: displayHeight };
      const [x0, y0] = ptToCss(temp[0], temp[1], rect, natural.width, natural.height, dpi);
      const [x1, y1] = ptToCss(temp[2], temp[3], rect, natural.width, natural.height, dpi);
      context.strokeStyle = accentColor;
      context.lineWidth = 2;
      context.setLineDash([5, 3]);
      context.strokeRect(x0, y0, Math.max(1, x1 - x0), Math.max(1, y1 - y0));
    }
  }, [
    accentColor,
    displayHeight,
    displayWidth,
    dpi,
    fields,
    natural.height,
    natural.width,
    selected,
    showLabels,
    temp,
  ]);

  const onImageLoad = () => {
    const image = imageRef.current;
    if (!image) return;
    setNatural({ width: image.naturalWidth, height: image.naturalHeight });
  };

  const toPoint = useCallback(
    (event: ReactPointerEvent<HTMLCanvasElement>, canvas: HTMLCanvasElement) => {
      const rect = canvas.getBoundingClientRect();
      return cssToPt(
        event.clientX,
        event.clientY,
        rect,
        natural.width,
        natural.height,
        dpi,
      );
    },
    [dpi, natural.height, natural.width],
  );

  const onPointerDown = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    if (disabled || event.button !== 0) return;
    const canvas = canvasRef.current;
    if (!canvas || !natural.width) return;
    cancelledRef.current = false;
    event.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const point = toPoint(event, canvas);
    const localX = event.clientX - rect.left;
    const localY = event.clientY - rect.top;

    if (selected >= 0) {
      const selectedField = fields.find((item) => item.index === selected);
      if (selectedField && validBox(selectedField.field.box)) {
        const handleBox = clampBox(selectedField.field.box, pageWidthPt, pageHeightPt);
        const [handleX, handleY] = ptToCss(
          handleBox[2],
          handleBox[3],
          rect,
          natural.width,
          natural.height,
          dpi,
        );
        if (Math.hypot(localX - handleX, localY - handleY) <= 10) {
          dragRef.current = {
            mode: "resize",
            index: selected,
            start: point,
            original: [...selectedField.field.box],
          };
          canvas.setPointerCapture(event.pointerId);
          return;
        }
      }
    }

    for (let index = fields.length - 1; index >= 0; index -= 1) {
      const item = fields[index];
      if (validBox(item.field.box) && pointInBox(point, item.field.box)) {
        onSelect(item.index);
        dragRef.current = {
          mode: "move",
          index: item.index,
          start: point,
          original: [...item.field.box],
        };
        canvas.setPointerCapture(event.pointerId);
        return;
      }
    }

    onSelect(-1);
    dragRef.current = {
      mode: "new",
      index: -1,
      start: point,
      original: [0, 0, 0, 0],
    };
    canvas.setPointerCapture(event.pointerId);
    tempRef.current = null;
    setTemp(null);
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    const canvas = canvasRef.current;
    if (!drag || !canvas) return;
    const point = toPoint(event, canvas);
    let next: Box;
    if (drag.mode === "new") {
      next = boxFromDrag(drag.start, point);
    } else if (drag.mode === "move") {
      const dx = point[0] - drag.start[0];
      const dy = point[1] - drag.start[1];
      next = [
        drag.original[0] + dx,
        drag.original[1] + dy,
        drag.original[2] + dx,
        drag.original[3] + dy,
      ];
    } else {
      next = [drag.original[0], drag.original[1], point[0], point[1]];
    }
    next = clampBox(next, pageWidthPt, pageHeightPt);
    if (drag.mode === "new") {
      tempRef.current = next;
      setTemp(next);
    } else {
      onUpdate(drag.index, next);
    }
    onReadout(next);
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    const canvas = canvasRef.current;
    dragRef.current = null;
    if (canvas?.hasPointerCapture(event.pointerId)) {
      canvas.releasePointerCapture(event.pointerId);
    }
    const finalBox = tempRef.current;
    if (!cancelledRef.current && drag?.mode === "new" && finalBox) {
      if (
        Math.abs(finalBox[2] - finalBox[0]) > 2 &&
        Math.abs(finalBox[3] - finalBox[1]) > 2
      ) {
        onCreate(finalBox);
      }
    }
    cancelledRef.current = false;
    tempRef.current = null;
    setTemp(null);
    onReadout(null);
  };

  const onPointerCancel = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    const drag = dragRef.current;
    if (canvas?.hasPointerCapture(event.pointerId)) {
      canvas.releasePointerCapture(event.pointerId);
    }
    if (drag && drag.mode !== "new") {
      // A move/resize already applied to the field; put it back on cancel.
      onUpdate(drag.index, [...drag.original] as Box);
    }
    cancelledRef.current = true;
    dragRef.current = null;
    tempRef.current = null;
    setTemp(null);
    onReadout(null);
  };

  const zoomLabel = useMemo(() => {
    if (zoom === "fit") return "fit";
    return `${Math.round(zoom * 100)}%`;
  }, [zoom]);

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex shrink-0 flex-wrap items-center gap-1">
        <Button size="xs" variant={zoom === "fit" ? "primary" : "ghost"} onClick={() => setZoom("fit")}>
          <Maximize2 className="h-3 w-3" />
          Fit
        </Button>
        <Button size="xs" variant={zoom === 1 ? "primary" : "ghost"} onClick={() => setZoom(1)}>
          <Square className="h-3 w-3" />
          1:1
        </Button>
        <Button
          size="xs"
          variant="ghost"
          onClick={() => setZoom((current) => Math.min(4, (current === "fit" ? fitScale : current) * 1.25))}
          aria-label="Zoom in"
        >
          <Plus className="h-3 w-3" />
        </Button>
        <Button
          size="xs"
          variant="ghost"
          onClick={() => setZoom((current) => Math.max(0.1, (current === "fit" ? fitScale : current) / 1.25))}
          aria-label="Zoom out"
        >
          <Minus className="h-3 w-3" />
        </Button>
        <span className="ml-1 text-[11px] tabular-nums text-muted">{zoomLabel}</span>
        <Button
          size="xs"
          variant={showLabels ? "primary" : "ghost"}
          onClick={() => setShowLabels((value) => !value)}
          title="Toggle field labels"
          className="ml-2"
        >
          <Tags className="h-3 w-3" />
          Labels
        </Button>
      </div>

      <div
        ref={containerRef}
        className="relative min-h-0 flex-1 overflow-auto rounded-lg border border-line bg-slate-100 p-3"
      >
        {!src ? (
          <div className="flex h-full min-h-52 items-center justify-center px-6 text-center text-xs text-muted">
            {emptyMessage}
          </div>
        ) : imageError ? (
          <div className="flex h-full min-h-52 items-center justify-center px-6 text-center text-xs text-bad">
            Could not render the page. Check that the PDF path is readable.
          </div>
        ) : (
          <div
            className="relative mx-auto"
            style={{ width: displayWidth, height: displayHeight }}
          >
            <img
              ref={imageRef}
              src={src}
              alt="Reference page"
              draggable={false}
              onLoad={onImageLoad}
              onError={() => setImageError(true)}
              className="block select-none"
              style={{ width: displayWidth, height: displayHeight }}
            />
            <canvas
              ref={canvasRef}
              className={`absolute left-0 top-0 touch-none ${
                disabled ? "cursor-not-allowed" : "cursor-crosshair"
              }`}
              style={{ width: displayWidth, height: displayHeight }}
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={onPointerUp}
              onPointerCancel={onPointerCancel}
              aria-label="Field annotation canvas"
              aria-disabled={disabled}
            />
          </div>
        )}
      </div>
    </div>
  );
}
