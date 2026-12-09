import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { RecognitionConfig } from "@/api/types";

import { RecognitionEditor } from "./RecognitionEditor";

const pageTypes: [string, number][] = [
  ["summary", 1],
  ["detail", 2],
];

function recognition(): RecognitionConfig {
  return {
    ocr: "auto",
    ocr_engine: "auto",
    ocr_language: "eng",
    ocr_min_chars: 20,
    min_confidence: 0.6,
    layout_fallback: true,
    rules: [{ page_type: "summary", text_any: ["Statement"] }],
    sequence: ["summary"],
    page_map: { 2: "summary" },
  };
}

describe("RecognitionEditor", () => {
  it("commits rule lines as a list", () => {
    const onChange = vi.fn();
    const value = recognition();
    const view = render(
      <RecognitionEditor
        recognition={value}
        pageTypes={pageTypes}
        onChange={onChange}
      />,
    );

    const field = screen.getByLabelText("Rule 1 Any text");
    fireEvent.change(field, { target: { value: "Statement\nBalance due" } });

    expect(onChange).toHaveBeenLastCalledWith({
      rules: [
        {
          page_type: "summary",
          text_any: ["Statement", "Balance due"],
        },
      ],
    });

    // Re-render the way the provider would, so the textarea keeps the newlines.
    const patch = onChange.mock.calls.at(-1)?.[0] as Partial<RecognitionConfig>;
    view.rerender(
      <RecognitionEditor
        recognition={{ ...value, ...patch }}
        pageTypes={pageTypes}
        onChange={onChange}
      />,
    );
    expect(screen.getByLabelText("Rule 1 Any text")).toHaveValue(
      "Statement\nBalance due",
    );
  });

  it("only creates a rule after a condition is entered", () => {
    const onChange = vi.fn();
    render(
      <RecognitionEditor
        recognition={recognition()}
        pageTypes={pageTypes}
        onChange={onChange}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByText("new rule")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("New rule Any text"), {
      target: { value: "Balance due" },
    });
    expect(onChange).toHaveBeenLastCalledWith({
      rules: [
        { page_type: "summary", text_any: ["Statement"] },
        { page_type: "summary", text_any: ["Balance due"] },
      ],
    });
    expect(screen.queryByText("new rule")).not.toBeInTheDocument();
  });

  it("removes a rule when its last condition is cleared", () => {
    const onChange = vi.fn();
    render(
      <RecognitionEditor
        recognition={recognition()}
        pageTypes={pageTypes}
        onChange={onChange}
      />,
    );

    fireEvent.change(screen.getByLabelText("Rule 1 Any text"), {
      target: { value: "" },
    });

    expect(onChange).toHaveBeenLastCalledWith({ rules: [] });
  });

  it("adds and removes sequence steps", () => {
    const onChange = vi.fn();
    render(
      <RecognitionEditor
        recognition={recognition()}
        pageTypes={pageTypes}
        onChange={onChange}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Add step" }));
    expect(onChange).toHaveBeenLastCalledWith({
      sequence: ["summary", "summary"],
    });

    fireEvent.click(screen.getByLabelText("Remove sequence step 1"));
    expect(onChange).toHaveBeenLastCalledWith({ sequence: [] });
  });

  it("toggles sequence flags and edits the page map", () => {
    const onChange = vi.fn();
    render(
      <RecognitionEditor
        recognition={recognition()}
        pageTypes={pageTypes}
        onChange={onChange}
      />,
    );

    fireEvent.click(screen.getByLabelText("repeat"));
    expect(onChange).toHaveBeenLastCalledWith({
      sequence: [{ page_type: "summary", repeat: true }],
    });

    fireEvent.click(screen.getByRole("button", { name: "Add override" }));
    expect(onChange).toHaveBeenLastCalledWith({
      page_map: { "2": "summary", "3": "summary" },
    });

    fireEvent.change(screen.getByLabelText("Page map row 1 page type"), {
      target: { value: "detail" },
    });
    expect(onChange).toHaveBeenLastCalledWith({
      page_map: { "2": "detail" },
    });

    fireEvent.click(screen.getByLabelText("Remove page map row 1"));
    expect(onChange).toHaveBeenLastCalledWith({ page_map: undefined });
  });

  it("updates OCR settings", () => {
    const onChange = vi.fn();
    render(
      <RecognitionEditor
        recognition={recognition()}
        pageTypes={pageTypes}
        onChange={onChange}
      />,
    );

    fireEvent.change(screen.getByLabelText("OCR mode"), {
      target: { value: "always" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ ocr: "always" });

    fireEvent.change(screen.getByLabelText("OCR engine"), {
      target: { value: "tesseract" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ ocr_engine: "tesseract" });

    fireEvent.change(screen.getByLabelText("OCR language"), {
      target: { value: "deu" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ ocr_language: "deu" });

    fireEvent.click(screen.getByLabelText("Layout fallback"));
    expect(onChange).toHaveBeenLastCalledWith({ layout_fallback: false });
  });
});
