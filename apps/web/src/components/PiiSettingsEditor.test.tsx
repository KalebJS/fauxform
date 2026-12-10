import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { PiiConfig } from "@/api/types";

import { PiiSettingsEditor } from "./PiiSettingsEditor";

const pii: PiiConfig = {
  detector: "regex",
  language: "en",
  model: "en_core_web_lg",
  min_confidence: 0.5,
  scan_on_run: false,
  entity_match_threshold: 0.85,
};

describe("PiiSettingsEditor", () => {
  it("edits detector policy and scan-on-run", () => {
    const onChange = vi.fn();
    render(<PiiSettingsEditor pii={pii} onChange={onChange} />);

    fireEvent.change(screen.getByLabelText("PII detector"), {
      target: { value: "presidio" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ detector: "presidio" });

    fireEvent.change(screen.getByLabelText("PII language"), {
      target: { value: "fr" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ language: "fr" });

    fireEvent.change(screen.getByLabelText("PII model"), {
      target: { value: "fr_core_news_lg" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ model: "fr_core_news_lg" });

    fireEvent.change(screen.getByLabelText("PII min confidence"), {
      target: { value: "0.7" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ min_confidence: 0.7 });

    fireEvent.change(screen.getByLabelText("PII entity match threshold"), {
      target: { value: "0.75" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ entity_match_threshold: 0.75 });

    fireEvent.click(screen.getByLabelText("Scan on run (queue only)"));
    expect(onChange).toHaveBeenLastCalledWith({ scan_on_run: true });
  });

  it("deletes optional model and threshold when cleared", () => {
    const onChange = vi.fn();
    render(<PiiSettingsEditor pii={pii} onChange={onChange} />);

    fireEvent.change(screen.getByLabelText("PII model"), {
      target: { value: "" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ model: undefined });

    fireEvent.change(screen.getByLabelText("PII min confidence"), {
      target: { value: "" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ min_confidence: undefined });

    fireEvent.change(screen.getByLabelText("PII entity match threshold"), {
      target: { value: "" },
    });
    expect(onChange).toHaveBeenLastCalledWith({
      entity_match_threshold: undefined,
    });
  });

  it("uses defaults when the config has no pii block", () => {
    render(<PiiSettingsEditor pii={undefined} onChange={vi.fn()} />);

    expect(screen.getByLabelText("PII detector")).toHaveValue("forms");
    expect(screen.getByLabelText("PII language")).toHaveValue("en");
    expect(screen.getByLabelText("PII model")).toHaveValue("");
    expect(screen.getByLabelText("PII min confidence")).toHaveValue(null);
    expect(screen.getByLabelText("PII entity match threshold")).toHaveValue(0.8);
    expect(screen.getByLabelText("Scan on run (queue only)")).not.toBeChecked();
  });
});
