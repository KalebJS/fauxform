import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const routerState = vi.hoisted(() => ({
  config: undefined as string | undefined,
}));

vi.mock("@tanstack/react-router", () => ({
  useRouterState: ({
    select,
  }: {
    select: (state: {
      location: { search: { config?: string } };
    }) => unknown;
  }) => select({ location: { search: { config: routerState.config } } }),
}));

vi.mock("sonner", () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}));

vi.mock("@/api/client", () => ({
  api: {
    config: vi.fn(),
    saveConfig: vi.fn(),
  },
}));

import { api } from "@/api/client";
import type { ConfigResponse } from "@/api/types";

import { ConfigProvider, useConfig } from "./config";

const mockedConfig = vi.mocked(api.config);
const mockedSave = vi.mocked(api.saveConfig);

function response(name: string, path: string): ConfigResponse {
  return {
    version: 2,
    name,
    reference: { pdf: "/tmp/form.pdf", pages: { page_1: 1 }, dpi: 150 },
    fields: [
      {
        name: "holder_name",
        page_type: "page_1",
        kind: "text",
        box: [10, 20, 30, 40],
        generator: { type: "person_name" },
      },
    ],
    path,
    valid: true,
    validation_error: null,
  };
}

function multipageResponse(path: string): ConfigResponse {
  return {
    version: 2,
    name: "statement",
    reference: {
      pdf: "/tmp/statement.pdf",
      dpi: 150,
      pages: { summary: 1, detail: 2 },
    },
    recognition: {
      rules: [
        { page_type: "summary", text_any: ["Summary"] },
        { page_type: "detail", text_any: ["Detail"] },
      ],
      sequence: ["summary", "detail"],
      page_map: { 1: "summary", 2: "detail" },
    },
    fields: [
      {
        name: "holder_name",
        page_type: "summary",
        kind: "text",
        box: [10, 20, 30, 40],
        generator: { type: "person_name" },
      },
    ],
    path,
    valid: true,
    validation_error: null,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((resolver) => {
    resolve = resolver;
  });
  return { promise, resolve };
}

function Probe() {
  const config = useConfig();
  return (
    <div>
      <span data-testid="name">{config.raw?.name ?? "none"}</span>
      <span data-testid="path">{config.configPath ?? "none"}</span>
      <span data-testid="dirty">{String(config.dirty)}</span>
      <span data-testid="fields">
        {config.fields.map((field) => field.name).join(",")}
      </span>
      <span data-testid="ocr">{config.raw?.recognition?.ocr ?? "none"}</span>
      <span data-testid="crop">{config.raw?.preprocess?.crop ?? "none"}</span>
      <span data-testid="types">
        {config.pageTypes.map(([name, page]) => `${name}:${page}`).join(",")}
      </span>
      <span data-testid="field-types">
        {config.fields.map((field) => field.page_type).join(",")}
      </span>
      <span data-testid="parse">{JSON.stringify(config.raw?.parse ?? null)}</span>
      <button onClick={() => config.updateField(0, { name: "changed" })}>edit</button>
      <button onClick={() => config.addPageType("extra", 3)}>add type</button>
      <button onClick={() => config.renamePageType("summary", "cover")}>
        rename type
      </button>
      <button onClick={() => config.setPageTypePage("summary", 4)}>
        retarget type
      </button>
      <button onClick={() => config.removePageType("detail")}>remove type</button>
      <button onClick={() => config.updateRecognition({ ocr: "never" })}>
        recognition
      </button>
      <button onClick={() => config.updatePreprocess({ crop: "off" })}>
        preprocess
      </button>
      <button onClick={() => config.updatePii({ scan_on_run: true })}>pii</button>
      <button
        onClick={() =>
          config.updateParsePolicy("summary", {
            mode: "dynamic",
            action: "redact_all",
            region: [36, 90, 576, 650],
          })
        }
      >
        parse policy
      </button>
      <button onClick={() => config.updateParseFallback({ mode: "dynamic" })}>
        parse fallback
      </button>
      <button onClick={() => config.updateReference({ pdf: "/tmp/new.pdf" })}>
        reference
      </button>
      <button onClick={() => void config.reload()}>reload</button>
      <button onClick={() => void config.save()}>save</button>
    </div>
  );
}

beforeEach(() => {
  routerState.config = undefined;
  mockedConfig.mockReset();
  mockedSave.mockReset();
});

describe("ConfigProvider", () => {
  it("ignores a stale load response after the config path changes", async () => {
    routerState.config = "a.yaml";
    const first = deferred<ConfigResponse>();
    mockedConfig.mockReturnValueOnce(first.promise);

    const view = render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await waitFor(() => expect(mockedConfig).toHaveBeenCalledWith("a.yaml"));

    routerState.config = "b.yaml";
    const second = deferred<ConfigResponse>();
    mockedConfig.mockReturnValueOnce(second.promise);
    view.rerender(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await waitFor(() => expect(mockedConfig).toHaveBeenCalledWith("b.yaml"));

    await act(async () => second.resolve(response("B", "b.yaml")));
    await screen.findByText("B");

    await act(async () => first.resolve(response("A", "a.yaml")));
    expect(screen.getByTestId("name")).toHaveTextContent("B");
    expect(screen.getByTestId("path")).toHaveTextContent("b.yaml");
    expect(await screen.findByTestId("name")).toHaveTextContent("B");
  });

  it("marks edits dirty and clears the flag after a full-payload save", async () => {
    routerState.config = "a.yaml";
    mockedConfig.mockResolvedValueOnce(response("A", "a.yaml"));
    mockedSave.mockResolvedValueOnce({ ok: true, path: "a.yaml" });

    render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await screen.findByText("A");
    expect(screen.getByTestId("dirty")).toHaveTextContent("false");

    fireEvent.click(screen.getByRole("button", { name: "edit" }));
    expect(screen.getByTestId("dirty")).toHaveTextContent("true");

    fireEvent.click(screen.getByRole("button", { name: "save" }));
    await waitFor(() => {
      expect(screen.getByTestId("dirty")).toHaveTextContent("false");
    });
    expect(mockedSave).toHaveBeenCalledTimes(1);
    const [, payload] = mockedSave.mock.calls[0];
    expect(payload.fields[0]?.name).toBe("changed");
    expect(payload.name).toBe("A");
  });

  it("persists recognition and preprocess edits in the raw payload", async () => {
    routerState.config = "a.yaml";
    mockedConfig.mockResolvedValueOnce(response("A", "a.yaml"));
    mockedSave.mockResolvedValueOnce({ ok: true, path: "a.yaml" });

    render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await screen.findByText("A");

    fireEvent.click(screen.getByRole("button", { name: "recognition" }));
    fireEvent.click(screen.getByRole("button", { name: "preprocess" }));
    fireEvent.click(screen.getByRole("button", { name: "pii" }));
    expect(screen.getByTestId("ocr")).toHaveTextContent("never");
    expect(screen.getByTestId("crop")).toHaveTextContent("off");
    expect(screen.getByTestId("dirty")).toHaveTextContent("true");

    fireEvent.click(screen.getByRole("button", { name: "save" }));
    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1));
    const [, payload] = mockedSave.mock.calls[0];
    expect(payload.recognition?.ocr).toBe("never");
    expect(payload.preprocess?.crop).toBe("off");
    expect(payload.pii?.scan_on_run).toBe(true);
  });

  it("keeps accepted fields when saving after a reload", async () => {
    routerState.config = "a.yaml";
    mockedConfig.mockResolvedValueOnce(response("A", "a.yaml"));
    mockedSave.mockResolvedValueOnce({ ok: true, path: "a.yaml" });

    render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await screen.findByText("A");
    expect(screen.getByTestId("fields")).toHaveTextContent("holder_name");

    // Accepting a PII candidate rewrites the config on disk; ReviewStep calls
    // reload() so the next Save carries the new field instead of the stale list.
    const accepted = response("A", "a.yaml");
    accepted.fields = [
      ...accepted.fields,
      {
        name: "pii_email",
        page_type: "page_1",
        kind: "text",
        box: [40, 50, 60, 70],
        generator: { type: "email" },
        source: "auto_pii",
      },
    ];
    mockedConfig.mockResolvedValueOnce(accepted);
    fireEvent.click(screen.getByRole("button", { name: "reload" }));
    await waitFor(() =>
      expect(screen.getByTestId("fields")).toHaveTextContent("holder_name,pii_email"),
    );

    fireEvent.click(screen.getByRole("button", { name: "save" }));
    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1));
    const [, payload] = mockedSave.mock.calls[0];
    expect(payload.fields.map((field) => field.name)).toEqual([
      "holder_name",
      "pii_email",
    ]);
  });

  it("adopts the absolute path returned after saving a relative config", async () => {
    routerState.config = "configs/form.yaml";
    mockedConfig.mockResolvedValueOnce(response("A", "/work/configs/form.yaml"));
    mockedSave.mockResolvedValueOnce({ ok: true, path: "/work/configs/form.yaml" });

    render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await screen.findByText("A");
    expect(screen.getByTestId("path")).toHaveTextContent("/work/configs/form.yaml");

    fireEvent.click(screen.getByRole("button", { name: "save" }));
    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1));
    expect(mockedSave.mock.calls[0][0]).toBe("/work/configs/form.yaml");
    await waitFor(() =>
      expect(screen.getByTestId("path")).toHaveTextContent("/work/configs/form.yaml"),
    );
  });

  it("adds, renames and removes page types with routing in sync", async () => {
    routerState.config = "statement.yaml";
    mockedConfig.mockResolvedValueOnce(multipageResponse("statement.yaml"));
    mockedSave.mockResolvedValueOnce({ ok: true, path: "statement.yaml" });

    render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await screen.findByText("statement");

    fireEvent.click(screen.getByRole("button", { name: "add type" }));
    expect(screen.getByTestId("types")).toHaveTextContent(
      "summary:1,detail:2,extra:3",
    );

    fireEvent.click(screen.getByRole("button", { name: "retarget type" }));
    expect(screen.getByTestId("types")).toHaveTextContent(
      "summary:4,detail:2,extra:3",
    );

    fireEvent.click(screen.getByRole("button", { name: "rename type" }));
    expect(screen.getByTestId("types")).toHaveTextContent(
      "cover:4,detail:2,extra:3",
    );
    expect(screen.getByTestId("field-types")).toHaveTextContent("cover");

    fireEvent.click(screen.getByRole("button", { name: "remove type" }));
    expect(screen.getByTestId("types")).toHaveTextContent("cover:4,extra:3");

    fireEvent.click(screen.getByRole("button", { name: "save" }));
    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1));
    const [, payload] = mockedSave.mock.calls[0];
    expect(payload.reference.pages).toEqual({ cover: 4, extra: 3 });
    expect(payload.fields[0]?.page_type).toBe("cover");
    expect(payload.recognition?.rules).toEqual([
      { page_type: "cover", text_any: ["Summary"] },
    ]);
    expect(payload.recognition?.sequence).toEqual(["cover"]);
    expect(payload.recognition?.page_map).toEqual({ 1: "cover" });
  });

  it("persists parse policy and fallback edits in the raw payload", async () => {
    routerState.config = "statement.yaml";
    mockedConfig.mockResolvedValueOnce(multipageResponse("statement.yaml"));
    mockedSave.mockResolvedValueOnce({ ok: true, path: "statement.yaml" });

    render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await screen.findByText("statement");

    fireEvent.click(screen.getByRole("button", { name: "parse policy" }));
    fireEvent.click(screen.getByRole("button", { name: "parse fallback" }));
    expect(screen.getByTestId("dirty")).toHaveTextContent("true");
    expect(screen.getByTestId("parse")).toHaveTextContent("redact_all");

    fireEvent.click(screen.getByRole("button", { name: "save" }));
    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1));
    const [, payload] = mockedSave.mock.calls[0];
    expect(payload.parse?.pages?.summary).toMatchObject({
      mode: "dynamic",
      action: "redact_all",
      region: [36, 90, 576, 650],
    });
    expect(payload.parse?.fallback?.mode).toBe("dynamic");
  });

  it("keeps page types when the reference PDF changes before save", async () => {
    routerState.config = "statement.yaml";
    mockedConfig.mockResolvedValueOnce(multipageResponse("statement.yaml"));
    mockedSave.mockResolvedValueOnce({ ok: true, path: "statement.yaml" });

    render(
      <ConfigProvider>
        <Probe />
      </ConfigProvider>,
    );
    await screen.findByText("statement");

    fireEvent.click(screen.getByRole("button", { name: "reference" }));
    fireEvent.click(screen.getByRole("button", { name: "save" }));
    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1));

    const [, payload] = mockedSave.mock.calls[0];
    expect(payload.version).toBe(2);
    expect(payload.reference.pdf).toBe("/tmp/new.pdf");
    expect(payload.reference.pages).toEqual({ summary: 1, detail: 2 });
    expect(payload.fields[0].page_type).toBe("summary");
  });
});
