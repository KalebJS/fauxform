import { fireEvent, render } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { PageCanvas } from "./PageCanvas";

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

function drawOnCanvas(disabled: boolean) {
  const onCreate = vi.fn();
  const { container } = render(
    <PageCanvas
      src="/page.png"
      dpi={150}
      fields={[]}
      selected={-1}
      disabled={disabled}
      onSelect={vi.fn()}
      onCreate={onCreate}
      onUpdate={vi.fn()}
      onReadout={vi.fn()}
    />,
  );

  const image = container.querySelector("img") as HTMLImageElement;
  Object.defineProperty(image, "naturalWidth", { value: 1200, configurable: true });
  Object.defineProperty(image, "naturalHeight", { value: 1600, configurable: true });
  fireEvent.load(image);

  const canvas = container.querySelector("canvas") as HTMLCanvasElement;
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

  fireEvent.pointerDown(canvas, { button: 0, clientX: 20, clientY: 20, pointerId: 1 });
  fireEvent.pointerMove(canvas, { clientX: 120, clientY: 120, pointerId: 1 });
  fireEvent.pointerUp(canvas, { clientX: 120, clientY: 120, pointerId: 1 });
  return onCreate;
}

describe("PageCanvas", () => {
  it("creates a field from a drag", () => {
    const onCreate = drawOnCanvas(false);
    expect(onCreate).toHaveBeenCalledTimes(1);
  });

  it("cannot draw when the view is not the reference page", () => {
    const onCreate = drawOnCanvas(true);
    expect(onCreate).not.toHaveBeenCalled();
  });

  it("restores a moved field when the pointer gesture is cancelled", () => {
    const onUpdate = vi.fn();
    const field = {
      index: 0,
      field: {
        name: "holder",
        page: 1,
        kind: "text",
        box: [10, 10, 100, 40],
      },
    };
    const { container } = render(
      <PageCanvas
        src="/page.png"
        dpi={150}
        fields={[field]}
        selected={-1}
        disabled={false}
        onSelect={vi.fn()}
        onCreate={vi.fn()}
        onUpdate={onUpdate}
        onReadout={vi.fn()}
      />,
    );

    const image = container.querySelector("img") as HTMLImageElement;
    Object.defineProperty(image, "naturalWidth", { value: 1200, configurable: true });
    Object.defineProperty(image, "naturalHeight", { value: 1600, configurable: true });
    fireEvent.load(image);

    const canvas = container.querySelector("canvas") as HTMLCanvasElement;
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

    fireEvent.pointerDown(canvas, { button: 0, clientX: 30, clientY: 30, pointerId: 1 });
    fireEvent.pointerMove(canvas, { clientX: 60, clientY: 60, pointerId: 1 });
    expect(onUpdate).toHaveBeenCalled();
    fireEvent.pointerCancel(canvas, { pointerId: 1 });

    expect(onUpdate).toHaveBeenLastCalledWith(0, [10, 10, 100, 40]);
  });
});
