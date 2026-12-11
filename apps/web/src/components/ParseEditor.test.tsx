import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { ConfigRaw, PdfPageInfo } from "@/api/types";

import { ParseEditor } from "./ParseEditor";

beforeAll(() => {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  globalThis.ResizeObserver = ResizeObserverStub as never;
  const context = new Proxy(
    {},
    {
      get: (_target, prop) => {
        if (prop === "measureText") return () => ({ width: 0 });
        return vi.fn();
      },
      set: () => true,
    },
  );
  HTMLCanvasElement.prototype.getContext = vi.fn(() => context) as never;
  HTMLCanvasElement.prototype.setPointerCapture = vi.fn();
  HTMLCanvasElement.prototype.releasePointerCapture = vi.fn();
  HTMLCanvasElement.prototype.hasPointerCapture = vi.fn(() => false);
});

beforeEach(() => {
  window.sessionStorage.clear();
});

const config: ConfigRaw = {
  version: 2,
  name: "notes",
  reference: {
    pdf: "/tmp/notes.pdf",
    dpi: 150,
    pages: { summary: 1, notes: 2 },
  },
  fields: [
    {
      name: "summary_holder",
      page_type: "summary",
      kind: "text",
      box: [100, 100, 200, 120],
    },
    {
      name: "notes_date",
      page_type: "notes",
      kind: "text",
      box: [100, 700, 200, 720],
    },
  ],
  parse: {
    pages: {
      notes: {
        mode: "dynamic",
        action: "redact_all",
        redaction_style: "bar",
        region: [36, 90, 576, 650],
        ocr: "auto",
        ocr_engine: "rapidocr",
        detectors: ["forms", "regex"],
      },
    },
  },
};

const pdfPages: PdfPageInfo[] = [
  { page: 1, width_pt: 612, height_pt: 792, rotation: 0, label: "1" },
  { page: 2, width_pt: 612, height_pt: 792, rotation: 0, label: "2" },
];

function renderEditor(overrides: Partial<ConfigRaw> = {}) {
  const onPolicyChange = vi.fn();
  const onFallbackChange = vi.fn();
  const view = render(
    <ParseEditor
      config={{ ...config, ...overrides }}
      pageTypes={[
        ["summary", 1],
        ["notes", 2],
      ]}
      referencePdf="/tmp/notes.pdf"
      pages={pdfPages}
      onPolicyChange={onPolicyChange}
      onFallbackChange={onFallbackChange}
    />,
  );
  return { onPolicyChange, onFallbackChange, view };
}

function selectNotes() {
  fireEvent.change(screen.getByLabelText("Parse page type"), {
    target: { value: "notes" },
  });
}

describe("ParseEditor", () => {
  it("starts on a static page type and enables a dynamic policy", () => {
    const { onPolicyChange } = renderEditor();

    expect(screen.getByText(/uses static fields only/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Enable dynamic parse"));

    expect(onPolicyChange).toHaveBeenCalledWith("summary", {
      mode: "dynamic",
      action: "redact_all",
      redaction_style: "bar",
      ocr: "auto",
      ocr_engine: "rapidocr",
      detectors: ["forms", "regex"],
    });
  });

  it("lists dynamic page types without opening the selector", () => {
    renderEditor();

    expect(screen.getByText("1 dynamic")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^notes/ }));

    expect(screen.getByLabelText("Parse page type")).toHaveValue("notes");
    expect(screen.getByLabelText("Parse action")).toBeInTheDocument();
  });

  it("remembers the last page type being edited", () => {
    const first = renderEditor();
    selectNotes();
    first.view.unmount();

    renderEditor();
    expect(screen.getByLabelText("Parse page type")).toHaveValue("notes");
    expect(screen.getByLabelText("Parse action")).toBeInTheDocument();
  });

  it("forces RapidOCR when switching to detection", () => {
    const { onPolicyChange } = renderEditor();
    selectNotes();

    fireEvent.change(screen.getByLabelText("Parse action"), {
      target: { value: "redact_detected" },
    });

    expect(onPolicyChange).toHaveBeenLastCalledWith("notes", {
      action: "redact_detected",
      ocr: "always",
      ocr_engine: "rapidocr",
    });
  });

  it("warns when a whole-page region would cover static fields", () => {
    renderEditor({
      parse: {
        pages: {
          notes: {
            mode: "dynamic",
            action: "redact_all",
            redaction_style: "bar",
          },
        },
      },
    });
    selectNotes();

    expect(screen.getByText(/No region set, so the whole page/)).toBeInTheDocument();
    expect(screen.getByText(/notes_date/)).toBeInTheDocument();
  });

  it("edits action, style and detection settings", () => {
    const { onPolicyChange } = renderEditor({
      parse: {
        pages: {
          notes: {
            mode: "dynamic",
            action: "redact_detected",
            redaction_style: "bar",
            region: [36, 90, 576, 650],
            ocr: "always",
            ocr_engine: "rapidocr",
            detectors: ["forms", "regex"],
          },
        },
      },
    });
    selectNotes();

    fireEvent.change(screen.getByLabelText("Parse action"), {
      target: { value: "redact_all" },
    });
    expect(onPolicyChange).toHaveBeenLastCalledWith("notes", {
      action: "redact_all",
    });

    fireEvent.change(screen.getByLabelText("Parse redaction style"), {
      target: { value: "erase" },
    });
    expect(onPolicyChange).toHaveBeenLastCalledWith("notes", {
      redaction_style: "erase",
    });

    fireEvent.click(screen.getByLabelText("Detector presidio"));
    expect(onPolicyChange).toHaveBeenLastCalledWith("notes", {
      detectors: ["forms", "regex", "presidio"],
    });

    fireEvent.change(screen.getByLabelText("On low OCR"), {
      target: { value: "review" },
    });
    expect(onPolicyChange).toHaveBeenLastCalledWith("notes", {
      on_low_ocr: "review",
    });

    fireEvent.change(screen.getByLabelText("Min OCR confidence"), {
      target: { value: "0.8" },
    });
    expect(onPolicyChange).toHaveBeenLastCalledWith("notes", {
      min_ocr_confidence: 0.8,
    });
  });

  it("edits the region numerically", () => {
    const { onPolicyChange } = renderEditor();
    selectNotes();

    fireEvent.change(screen.getByLabelText("Parse region x0"), {
      target: { value: "40" },
    });

    expect(onPolicyChange).toHaveBeenLastCalledWith("notes", {
      region: [40, 90, 576, 650],
    });
  });

  it("draws a new region on the reference page", () => {
    const { onPolicyChange } = renderEditor();
    selectNotes();

    const image = document.querySelector("img") as HTMLImageElement;
    Object.defineProperty(image, "naturalWidth", { value: 1200, configurable: true });
    Object.defineProperty(image, "naturalHeight", { value: 1600, configurable: true });
    fireEvent.load(image);

    const canvas = document.querySelector("canvas") as HTMLCanvasElement;
    canvas.getBoundingClientRect = () =>
      ({
        left: 0,
        top: 0,
        width: 600,
        height: 800,
        right: 600,
        bottom: 800,
        x: 0,
        y: 0,
        toJSON: () => ({}),
      }) as DOMRect;

    fireEvent.pointerDown(canvas, {
      button: 0,
      clientX: 20,
      clientY: 20,
      pointerId: 1,
    });
    fireEvent.pointerMove(canvas, { clientX: 220, clientY: 220, pointerId: 1 });
    fireEvent.pointerUp(canvas, { clientX: 220, clientY: 220, pointerId: 1 });

    expect(onPolicyChange).toHaveBeenCalled();
    const patch = onPolicyChange.mock.calls.at(-1)?.[1] as {
      region?: number[];
    };
    expect(patch.region).toHaveLength(4);
    expect(patch.region?.[2]).toBeGreaterThan(patch.region?.[0] ?? 0);
  });

  it("enables the fallback policy", () => {
    const { onFallbackChange } = renderEditor();

    fireEvent.click(screen.getByLabelText("Fallback enabled"));
    expect(onFallbackChange).toHaveBeenLastCalledWith({
      mode: "dynamic",
      action: "redact_all",
      redaction_style: "bar",
    });
  });

  it("configures an enabled fallback policy", () => {
    const { onFallbackChange } = renderEditor({
      parse: {
        ...config.parse,
        fallback: {
          mode: "dynamic",
          action: "redact_all",
          redaction_style: "bar",
        },
      },
    });

    fireEvent.change(screen.getByLabelText("Fallback redaction style"), {
      target: { value: "erase" },
    });
    expect(onFallbackChange).toHaveBeenLastCalledWith({
      redaction_style: "erase",
    });

    fireEvent.click(screen.getByLabelText("Fallback whole page"));
    const patch = onFallbackChange.mock.calls.at(-1)?.[0] as {
      region?: number[];
    };
    expect(patch.region).toHaveLength(4);
  });
});
