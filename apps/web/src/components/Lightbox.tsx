import { useEffect } from "react";

import { Button } from "@/components/ui";

type LightboxProps = {
  src: string;
  title: string;
  meta?: unknown;
  onClose: () => void;
};

export function Lightbox({ src, title, meta, onClose }: LightboxProps) {
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-6"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="flex max-h-full w-full max-w-4xl flex-col gap-2">
        <div className="flex items-center justify-between gap-3 text-white">
          <div className="truncate text-sm font-medium">{title}</div>
          <Button size="sm" variant="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto rounded-lg bg-white p-3">
          <img src={src} alt={title} className="mx-auto max-h-[58vh] object-contain" />
          {meta ? (
            <pre className="mt-3 max-h-52 overflow-auto rounded-md bg-slate-950 p-3 font-mono text-[11px] leading-5 text-slate-100">
              {JSON.stringify(meta, null, 2)}
            </pre>
          ) : null}
        </div>
      </div>
    </div>
  );
}
