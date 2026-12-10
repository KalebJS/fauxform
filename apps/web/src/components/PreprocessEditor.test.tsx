import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { PreprocessConfig } from "@/api/types";

import { PreprocessEditor } from "./PreprocessEditor";

const preprocess: PreprocessConfig = {
  auto_rotate: true,
  crop: "content",
  deskew: "straighten",
  perspective: false,
  margin_pt: 6,
};

describe("PreprocessEditor", () => {
  it("edits crop, deskew, margin and rotation", () => {
    const onChange = vi.fn();
    render(<PreprocessEditor preprocess={preprocess} v2 onChange={onChange} />);

    fireEvent.change(screen.getByLabelText("Crop mode"), {
      target: { value: "off" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ crop: "off" });

    fireEvent.change(screen.getByLabelText("Deskew mode"), {
      target: { value: "rotate-back" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ deskew: "rotate-back" });

    fireEvent.change(screen.getByLabelText("Margin in points"), {
      target: { value: "12" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ margin_pt: 12 });

    fireEvent.click(screen.getByLabelText("Auto rotate"));
    expect(onChange).toHaveBeenLastCalledWith({ auto_rotate: false });

    fireEvent.click(screen.getByLabelText("Perspective (raster pages)"));
    expect(onChange).toHaveBeenLastCalledWith({ perspective: true });
  });

  it("uses the v1 crop default when keys are absent", () => {
    const onChange = vi.fn();
    render(<PreprocessEditor preprocess={undefined} v2={false} onChange={onChange} />);

    expect(screen.getByLabelText("Crop mode")).toHaveValue("off");
    expect(screen.getByLabelText("Deskew mode")).toHaveValue("straighten");
    expect(screen.getByLabelText("Margin in points")).toHaveValue(6);
    expect(screen.getByLabelText("Auto rotate")).toBeChecked();
  });

  it("uses the v2 crop default when keys are absent", () => {
    const onChange = vi.fn();
    render(<PreprocessEditor preprocess={undefined} v2 onChange={onChange} />);

    expect(screen.getByLabelText("Crop mode")).toHaveValue("content");
  });
});
