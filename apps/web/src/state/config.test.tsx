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
    version: 1,
    name,
    reference: { pdf: "/tmp/form.pdf", page: 1, dpi: 150 },
    fields: [
      {
        name: "holder_name",
        page: 1,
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
      <span data-testid="ocr">{config.raw?.recognition?.ocr ?? "none"}</span>
      <span data-testid="crop">{config.raw?.preprocess?.crop ?? "none"}</span>
      <button onClick={() => config.updateField(0, { name: "changed" })}>edit</button>
      <button onClick={() => config.updateRecognition({ ocr: "never" })}>
        recognition
      </button>
      <button onClick={() => config.updatePreprocess({ crop: "off" })}>
        preprocess
      </button>
      <button onClick={() => config.updatePii({ scan_on_run: true })}>pii</button>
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
});
