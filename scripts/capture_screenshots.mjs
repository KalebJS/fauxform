#!/usr/bin/env node
/**
 * Capture reproducible README screenshots of the real formmask SPA.
 *
 * Usage (from the repo root):
 *   node scripts/capture_screenshots.mjs
 *
 * The script builds a clean demo workspace (outside the repo on macOS:
 * /Users/Shared/formmask-demo), generates deterministic fixtures and runs,
 * starts the FastAPI backend and the Vite dev server, then drives a local
 * headless Chromium over the DevTools protocol. Requires:
 *   - .venv from `uv sync`
 *   - `pnpm --dir apps/web install`
 *   - a Chromium/Chrome binary (CHROMIUM_BIN, or Playwright's cached Chromium)
 */

import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SHOTS = path.join(ROOT, "docs", "screenshots");
const DEMO =
  process.platform === "darwin"
    ? "/Users/Shared/formmask-demo"
    : path.join(os.tmpdir(), "formmask-demo");
const VIEWPORT = { width: 1440, height: 1000, scale: 2 };
const BIN = (name) => path.join(ROOT, ".venv", "bin", name);

function log(message) {
  process.stdout.write(`[capture] ${message}\n`);
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    stdio: "inherit",
    ...options,
  });
  if (result.status !== 0) {
    throw new Error(`${command} ${args.join(" ")} failed (${result.status})`);
  }
}

function copyFile(source, target) {
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.copyFileSync(source, target);
}

function readConfig(relative) {
  return fs.readFileSync(path.join(ROOT, relative), "utf8");
}

function addPii(text) {
  return `${text.trimEnd()}\npii:\n  detector: forms\n  scan_on_run: true\n  entity_match_threshold: 0.8\n`;
}

function ensureFixtures() {
  const generated = path.join(ROOT, "samples", "generated");
  const required = [
    "i9_filled.pdf",
    "i9_filled_alt.pdf",
    "notes_base.pdf",
    "notes_long.pdf",
  ];
  if (!required.every((name) => fs.existsSync(path.join(generated, name)))) {
    log("generating sample fixtures");
    run(BIN("python"), ["samples/make_samples.py"], { cwd: ROOT });
  }
}

function prepareDemo() {
  ensureFixtures();
  log(`preparing demo workspace at ${DEMO}`);
  fs.rmSync(DEMO, { recursive: true, force: true });
  fs.mkdirSync(path.join(DEMO, "samples", "generated"), { recursive: true });
  fs.mkdirSync(path.join(DEMO, "configs"), { recursive: true });

  for (const name of [
    "i9_filled.pdf",
    "i9_filled_alt.pdf",
    "notes_base.pdf",
    "notes_long.pdf",
  ]) {
    copyFile(
      path.join(ROOT, "samples", "generated", name),
      path.join(DEMO, "samples", "generated", name),
    );
  }

  fs.writeFileSync(
    path.join(DEMO, "configs", "i9-review.yaml"),
    addPii(readConfig("examples/real_forms/i9.yaml")),
  );
  fs.writeFileSync(
    path.join(DEMO, "configs", "notes-review.yaml"),
    addPii(readConfig("examples/notes/notes.yaml")),
  );

  const runs = [
    ["runs/i9", "configs/i9-review.yaml", "samples/generated/i9_filled.pdf"],
    ["runs/i9", "configs/i9-review.yaml", "samples/generated/i9_filled_alt.pdf"],
    ["runs/notes", "configs/notes-review.yaml", "samples/generated/notes_base.pdf"],
    ["runs/notes", "configs/notes-review.yaml", "samples/generated/notes_long.pdf"],
  ];
  for (const [out, config, input] of runs) {
    log(`running ${input}`);
    run(
      BIN("formmask"),
      ["run", "--config", config, "--input", input, "--out", out, "--seed", "7", "--review"],
      { cwd: DEMO },
    );
  }
}

function waitForHttp(url, timeoutMs = 60000) {
  const started = Date.now();
  return (async () => {
    while (Date.now() - started < timeoutMs) {
      try {
        const response = await fetch(url);
        if (response.ok) return;
      } catch {
        // not up yet
      }
      await sleep(200);
    }
    throw new Error(`timed out waiting for ${url}`);
  })();
}

function startProcess(command, args, options = {}) {
  const child = spawn(command, args, {
    stdio: ["ignore", "pipe", "pipe"],
    detached: true,
    ...options,
  });
  child.stdout.on("data", () => {});
  child.stderr.on("data", () => {});
  return child;
}

function stopProcess(child) {
  if (!child || child.killed) return;
  try {
    process.kill(-child.pid, "SIGTERM");
  } catch {
    try {
      child.kill("SIGTERM");
    } catch {
      // already gone
    }
  }
}

function compressLargeScreenshots() {
  const large = fs
    .readdirSync(SHOTS)
    .filter((name) => name.endsWith(".png"))
    .map((name) => path.join(SHOTS, name))
    .filter((file) => fs.statSync(file).size > 1_000_000);
  if (!large.length) return;
  log(`compressing ${large.length} large screenshot(s)`);
  run(
    BIN("python"),
    [
      "-c",
      `import sys
from PIL import Image
for name in sys.argv[1:]:
    image = Image.open(name).convert("RGB")
    palette = image.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    palette.save(name, optimize=True)`,
      ...large,
    ],
    { cwd: ROOT },
  );
}

function findChromium() {
  const candidates = [];
  if (process.env.CHROMIUM_BIN) candidates.push(process.env.CHROMIUM_BIN);
  const cacheRoots = [
    path.join(os.homedir(), "Library", "Caches", "ms-playwright"),
    path.join(os.homedir(), ".cache", "ms-playwright"),
  ];
  for (const cacheRoot of cacheRoots) {
    if (!fs.existsSync(cacheRoot)) continue;
    for (const entry of fs.readdirSync(cacheRoot).sort().reverse()) {
      if (!entry.startsWith("chromium")) continue;
      const base = path.join(cacheRoot, entry);
      for (const relative of [
        "chrome-headless-shell-mac-arm64/chrome-headless-shell",
        "chrome-headless-shell-mac-x64/chrome-headless-shell",
        "chrome-headless-shell-linux64/chrome-headless-shell",
        "chrome-linux/chrome-headless-shell",
        "chrome-linux/chrome",
        "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
        "chrome-mac-x64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
        "chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium",
      ]) {
        const candidate = path.join(base, relative);
        if (fs.existsSync(candidate)) candidates.push(candidate);
      }
    }
  }
  for (const binary of [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
  ]) {
    if (fs.existsSync(binary)) candidates.push(binary);
  }
  if (!candidates.length) {
    throw new Error(
      "No Chromium/Chrome binary found. Set CHROMIUM_BIN or install Playwright Chromium.",
    );
  }
  return candidates[0];
}

class CDP {
  constructor(url) {
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.socket = new WebSocket(url);
  }

  async open() {
    await new Promise((resolve, reject) => {
      this.socket.addEventListener("open", resolve, { once: true });
      this.socket.addEventListener("error", reject, { once: true });
    });
    this.socket.addEventListener("message", (event) => {
      const message = JSON.parse(String(event.data));
      if (message.id) {
        const pending = this.pending.get(message.id);
        if (!pending) return;
        this.pending.delete(message.id);
        if (message.error) pending.reject(new Error(message.error.message));
        else pending.resolve(message.result);
        return;
      }
      const listeners = this.listeners.get(message.method) ?? [];
      for (const listener of listeners) listener(message.params, message.sessionId);
    });
  }

  on(method, listener) {
    const current = this.listeners.get(method) ?? [];
    current.push(listener);
    this.listeners.set(method, current);
  }

  once(method, timeoutMs = 15000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error(`timeout waiting for ${method}`)), timeoutMs);
      const listener = (params) => {
        clearTimeout(timer);
        const current = this.listeners.get(method) ?? [];
        this.listeners.set(
          method,
          current.filter((item) => item !== listener),
        );
        resolve(params);
      };
      this.on(method, listener);
    });
  }

  send(method, params = {}, sessionId) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.socket.send(JSON.stringify({ id, method, params, sessionId }));
    });
  }
}

class Page {
  constructor(cdp, sessionId) {
    this.cdp = cdp;
    this.sessionId = sessionId;
  }

  send(method, params) {
    return this.cdp.send(method, params, this.sessionId);
  }

  async evaluate(expression) {
    const result = await this.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (result.exceptionDetails) {
      throw new Error(
        `evaluate failed: ${result.exceptionDetails.exception?.description ?? result.exceptionDetails.text}`,
      );
    }
    return result.result?.value;
  }

  async waitFor(expression, label, timeoutMs = 20000) {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
      try {
        if (await this.evaluate(expression)) return;
      } catch {
        // navigation in flight
      }
      await sleep(150);
    }
    throw new Error(`timed out waiting for ${label}`);
  }

  async goto(url) {
    const loaded = this.cdp.once("Page.loadEventFired");
    await this.send("Page.navigate", { url });
    await loaded;
    await this.waitFor(`document.readyState === "complete"`, "load");
  }

  async imagesReady() {
    await this.evaluate(`(async () => {
      await document.fonts.ready;
      const images = Array.from(document.images);
      await Promise.all(images.map((img) => img.complete ? null : new Promise((resolve) => {
        img.addEventListener("load", resolve, { once: true });
        img.addEventListener("error", resolve, { once: true });
        setTimeout(resolve, 4000);
      })));
      return true;
    })()`);
  }

  async screenshot(file) {
    await this.imagesReady();
    await sleep(350);
    const shot = await this.send("Page.captureScreenshot", {
      format: "png",
      fromSurface: true,
      captureBeyondViewport: false,
    });
    fs.writeFileSync(file, Buffer.from(shot.data, "base64"));
    log(`wrote ${path.relative(ROOT, file)}`);
  }
}

async function main() {
  prepareDemo();
  fs.mkdirSync(SHOTS, { recursive: true });

  const apiPort = await freePort();
  const vitePort = await freePort();
  const debugPort = await freePort();
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "formmask-chrome-"));
  const api = startProcess(
    BIN("python"),
    ["-m", "formmask_api", "--config", "configs/i9-review.yaml", "--port", String(apiPort)],
    { cwd: DEMO },
  );
  const vite = startProcess(
    "pnpm",
    [
      "--dir",
      "apps/web",
      "exec",
      "vite",
      "--host",
      "127.0.0.1",
      "--port",
      String(vitePort),
      "--strictPort",
    ],
    {
      cwd: ROOT,
      env: { ...process.env, VITE_API_TARGET: `http://127.0.0.1:${apiPort}` },
    },
  );
  let browser;
  let cdp;
  try {
    await waitForHttp(`http://127.0.0.1:${apiPort}/`);
    await waitForHttp(`http://127.0.0.1:${vitePort}/`);
    const base = `http://127.0.0.1:${vitePort}`;

    const chromium = findChromium();
    log(`launching ${chromium}`);
    browser = startProcess(chromium, [
      "--headless",
      "--no-sandbox",
      "--disable-gpu",
      "--hide-scrollbars",
      "--disable-dev-shm-usage",
      `--remote-debugging-port=${debugPort}`,
      `--user-data-dir=${profile}`,
      `--window-size=${VIEWPORT.width},${VIEWPORT.height}`,
    ]);
    await waitForHttp(`http://127.0.0.1:${debugPort}/json/version`);
    const version = await (await fetch(`http://127.0.0.1:${debugPort}/json/version`)).json();
    cdp = new CDP(version.webSocketDebuggerUrl);
    await cdp.open();
    const { targetId } = await cdp.send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await cdp.send("Target.attachToTarget", {
      targetId,
      flatten: true,
    });
    const page = new Page(cdp, sessionId);
    await page.send("Page.enable");
    await page.send("Runtime.enable");
    await page.send("Emulation.setDeviceMetricsOverride", {
      width: VIEWPORT.width,
      height: VIEWPORT.height,
      deviceScaleFactor: VIEWPORT.scale,
      mobile: false,
    });

    const query = (params) => new URLSearchParams(params).toString();
    const config = {
      i9: path.join(DEMO, "configs", "i9-review.yaml"),
      notes: path.join(DEMO, "configs", "notes-review.yaml"),
    };
    const i9Pdf = path.join(DEMO, "samples", "generated", "i9_filled.pdf");

    // 1. Document
    await page.goto(
      `${base}/document?${query({ config: config.i9, pdf: i9Pdf, page: "1" })}`,
    );
    await page.waitFor(
      `document.body.innerText.includes("i9-realistic") && document.body.innerText.includes("33 fields") && document.querySelectorAll("main img").length > 0`,
      "document view",
    );
    await page.screenshot(path.join(SHOTS, "document.png"));

    // 2. Template (notes packet: page types + dynamic parse editor)
    await page.goto(`${base}/template?${query({ config: config.notes, page: "3", pageType: "notes" })}`);
    await page.waitFor(
      `document.body.innerText.includes("notes-packet") && document.body.innerText.includes("dynamic · redact_all")`,
      "template view",
    );
    await page.evaluate(`(() => {
      const main = document.querySelector("main");
      if (main) main.scrollTop = 0;
      return true;
    })()`);
    await page.screenshot(path.join(SHOTS, "template.png"));

    // 3. Fields (I-9 employee page, selected field editor)
    await page.goto(
      `${base}/fields?${query({ config: config.i9, pageType: "employee", page: "1" })}`,
    );
    await page.waitFor(
      `document.body.innerText.includes("employee_last_name") && document.body.innerText.includes("33 field(s) in config")`,
      "fields view",
    );
    await page.evaluate(`(() => {
      const button = Array.from(document.querySelectorAll("button")).find((item) =>
        (item.innerText || "").includes("employee_last_name"),
      );
      if (button) button.click();
      const main = document.querySelector("main");
      if (main) main.scrollTop = 0;
      return Boolean(button);
    })()`);
    await page.waitFor(
      `Boolean(document.querySelector('select[aria-label="Generator type"]')) && document.body.innerText.includes("Box (pt)")`,
      "field editor",
    );
    await page.screenshot(path.join(SHOTS, "fields.png"));

    // 4. Run (I-9 reference run completes in the live app)
    await page.goto(
      `${base}/run?${query({ config: config.i9, pdf: i9Pdf, out: "runs/screenshot-run" })}`,
    );
    await page.waitFor(
      `document.body.innerText.includes("Run settings") && document.body.innerText.includes("i9_filled.pdf")`,
      "run view",
    );
    await page.evaluate(`(() => {
      const button = Array.from(document.querySelectorAll("button")).find((item) =>
        (item.innerText || "").includes("Test reference"),
      );
      if (button) button.click();
      return Boolean(button);
    })()`);
    await page.waitFor(
      `document.body.innerText.includes("Review results") && document.body.innerText.includes("done")`,
      "run job complete",
      60000,
    );
    await sleep(4200); // let the success toast expire
    await page.screenshot(path.join(SHOTS, "run.png"));

    // 5. Review fields (I-9 batch)
    await page.goto(
      `${base}/review?${query({ config: config.i9, out: "runs/i9", mode: "fields", doc: "0" })}`,
    );
    await page.waitFor(
      `document.body.innerText.includes("employee_last_name") && document.querySelectorAll("tbody tr").length > 2 && document.querySelectorAll("tbody img").length > 2`,
      "review fields",
    );
    await page.evaluate(`(() => {
      const boxes = Array.from(document.querySelectorAll("tbody input[type=checkbox]")).slice(0, 6);
      for (const box of boxes) {
        if (!box.checked) box.click();
      }
      return boxes.length;
    })()`);
    await page.waitFor(`document.body.innerText.includes("6 / ")`, "reviewed counter");
    await page.screenshot(path.join(SHOTS, "review-fields.png"));

    // 6. Review pages (notes packet, dynamic parse bar page)
    await page.goto(
      `${base}/review?${query({ config: config.notes, out: "runs/notes", mode: "pages", doc: "0" })}`,
    );
    await page.waitFor(
      `document.body.innerText.includes("Page inspector") || document.body.innerText.includes("Page 1")`,
      "review pages",
    );
    await page.evaluate(`(() => {
      const button = Array.from(document.querySelectorAll("aside, div button")).find((item) => {
        const text = (item.innerText || "").replace(/\\s+/g, " ").trim();
        return /^3\\s*notes/i.test(text);
      });
      if (button) button.click();
      return Boolean(button);
    })()`);
    await page.waitFor(
      `document.body.innerText.includes("Page 3 · notes") && document.body.innerText.includes("runtime")`,
      "notes page review",
    );
    await page.screenshot(path.join(SHOTS, "review-pages.png"));

    // 7. Review PII queue (I-9 entity suggestions)
    await page.goto(
      `${base}/review?${query({ config: config.i9, out: "runs/i9", mode: "pii", doc: "0" })}`,
    );
    await page.waitFor(
      `document.body.innerText.toLowerCase().includes("suggested entities") && document.body.innerText.includes("Employee") && document.querySelectorAll("main img").length > 3`,
      "review pii queue",
    );
    await page.evaluate(`(() => {
      const selects = Array.from(document.querySelectorAll("select"));
      const docSelect = selects.find((item) =>
        Array.from(item.options || []).some((option) => (option.textContent || "").includes("i9_filled.pdf")),
      );
      if (docSelect) {
        const option = Array.from(docSelect.options).find((item) =>
          (item.textContent || "").includes("i9_filled.pdf"),
        );
        if (option) {
          const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set;
          setter.call(docSelect, option.value);
          docSelect.dispatchEvent(new Event("change", { bubbles: true }));
        }
      }
      return Boolean(docSelect);
    })()`);
    await sleep(700);
    await page.waitFor(
      `document.body.innerText.toLowerCase().includes("suggested entities") && document.body.innerText.includes("Employee")`,
      "filtered pii queue",
    );
    await page.screenshot(path.join(SHOTS, "review-pii.png"));
    compressLargeScreenshots();
  } finally {
    try {
      if (cdp) await cdp.send("Browser.close");
    } catch {
      // browser already closing
    }
    stopProcess(browser);
    stopProcess(vite);
    stopProcess(api);
    fs.rmSync(profile, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
