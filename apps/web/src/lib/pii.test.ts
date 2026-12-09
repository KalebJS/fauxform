import { describe, expect, it } from "vitest";

import { normalizeConfigPath, sameConfigPath } from "./pii";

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
