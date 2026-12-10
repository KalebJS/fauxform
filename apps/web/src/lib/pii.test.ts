import { describe, expect, it } from "vitest";

import type { PiiQueueRow } from "@/api/types";

import {
  normalizeConfigPath,
  piiCandidateKey,
  piiQueueKey,
  sameConfigPath,
} from "./pii";

const row: PiiQueueRow = {
  input: "form.pdf",
  output: "form.masked.pdf",
  page: 1,
  text: "alice@example.com",
  pii_type: "email",
  confidence: 0.9,
  box: [10, 20, 30, 40],
  box_ref: [12, 22, 32, 42],
};

describe("piiQueueKey", () => {
  it("scopes accepted candidates to the output root and document", () => {
    expect(piiQueueKey(row, "/tmp/out-a")).not.toBe(piiQueueKey(row, "/tmp/out-b"));
    expect(piiQueueKey({ ...row, output: "other.masked.pdf" }, "/tmp/out")).not.toBe(
      piiQueueKey(row, "/tmp/out"),
    );
  });

  it("keeps rows from different runs or configs distinct", () => {
    expect(piiQueueKey({ ...row, run_id: "run-a" }, "/tmp/out")).not.toBe(
      piiQueueKey({ ...row, run_id: "run-b" }, "/tmp/out"),
    );
    expect(piiQueueKey({ ...row, config: "/tmp/a.yaml" }, "/tmp/out")).not.toBe(
      piiQueueKey({ ...row, config: "/tmp/b.yaml" }, "/tmp/out"),
    );
  });
});

describe("piiCandidateKey", () => {
  it("matches the same candidate within one scan result", () => {
    expect(piiCandidateKey(row)).toBe(piiCandidateKey({ ...row }));
  });

  it("distinguishes candidates by page, type, text or box", () => {
    expect(piiCandidateKey({ ...row, page: 2 })).not.toBe(piiCandidateKey(row));
    expect(piiCandidateKey({ ...row, pii_type: "phone" })).not.toBe(
      piiCandidateKey(row),
    );
    expect(piiCandidateKey({ ...row, text: "bob@example.com" })).not.toBe(
      piiCandidateKey(row),
    );
    expect(piiCandidateKey({ ...row, box_ref: [1, 2, 3, 4] })).not.toBe(
      piiCandidateKey(row),
    );
  });
});

describe("normalizeConfigPath", () => {
  it("collapses dot segments and duplicate separators", () => {
    expect(normalizeConfigPath("/tmp/./run//config.yaml")).toBe("/tmp/run/config.yaml");
    expect(normalizeConfigPath("./config.yaml")).toBe("config.yaml");
    expect(normalizeConfigPath("C:\\tmp\\run\\config.yaml")).toBe("C:/tmp/run/config.yaml");
  });

  it("preserves leading parent segments only for relative paths", () => {
    expect(normalizeConfigPath("../config.yaml")).toBe("../config.yaml");
    expect(normalizeConfigPath("/../config.yaml")).toBe("/config.yaml");
  });
});

describe("sameConfigPath", () => {
  it("matches equivalent config paths", () => {
    expect(sameConfigPath("/tmp/./run.yaml", "/tmp/run.yaml")).toBe(true);
    expect(sameConfigPath("./run.yaml", "run.yaml")).toBe(true);
  });

  it("rejects different or missing paths", () => {
    expect(sameConfigPath("/tmp/one.yaml", "/tmp/two.yaml")).toBe(false);
    expect(sameConfigPath(null, null)).toBe(false);
    expect(sameConfigPath("", "/tmp/run.yaml")).toBe(false);
  });
});
