import { useEffect, type ReactNode } from "react";
import { Link, useRouterState } from "@tanstack/react-router";
import {
  AlertTriangle,
  CheckSquare,
  FileText,
  LayoutTemplate,
  Play,
  RotateCcw,
  Save,
  ScanLine,
} from "lucide-react";
import { Toaster, toast } from "sonner";

import { Badge, Button } from "@/components/ui";
import { basename } from "@/lib/format";
import { cn } from "@/lib/cn";
import { defaultSearch, type Search } from "@/lib/search";
import { ConfigProvider, useConfig } from "@/state/config";

const steps = [
  { to: "/document", label: "Document", caption: "Inputs and reference", icon: FileText },
  { to: "/template", label: "Template", caption: "Pages and routing", icon: LayoutTemplate },
  { to: "/fields", label: "Fields", caption: "Draw and configure", icon: ScanLine },
  { to: "/run", label: "Run", caption: "Batch and test", icon: Play },
  { to: "/review", label: "Review", caption: "Crops and pages", icon: CheckSquare },
] as const;

function Shell({ children }: { children: ReactNode }) {
  const config = useConfig();
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const routeSearch = useRouterState({
    select: (state) => state.location.search as Partial<Search>,
  });
  const linkSearch: Search = { ...defaultSearch, ...routeSearch };
  const step = steps.find((candidate) => candidate.to === pathname) ?? steps[0];

  const save = async () => {
    try {
      await config.save();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    }
  };

  const reload = async () => {
    if (config.dirty && !window.confirm("Discard unsaved field changes?")) return;
    try {
      await config.reload();
      toast.success("Reloaded config");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    }
  };

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName ?? "";
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        if (config.dirty && config.configPath) void save();
        return;
      }
      if (pathname !== "/fields") return;
      if (event.key === "Escape") {
        config.select(-1);
        return;
      }
      if (
        (event.key === "Delete" || event.key === "Backspace") &&
        config.selected >= 0 &&
        !typing
      ) {
        event.preventDefault();
        config.deleteField(config.selected);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [config, pathname]);

  return (
    <div className="flex h-screen min-h-0 overflow-hidden bg-canvas text-ink">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-line bg-panel lg:flex">
        <div className="flex items-baseline gap-2 border-b border-line px-4 py-4">
          <span className="text-base font-bold tracking-tight">formmask</span>
          <span className="rounded-full bg-accent-soft px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-accent">
            alpha
          </span>
        </div>

        <nav className="flex flex-1 flex-col gap-1 p-2">
          {steps.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.to}
                to={item.to}
                search={linkSearch}
                className="group flex items-start gap-2.5 rounded-md px-2.5 py-2 text-left transition hover:bg-slate-50"
                activeProps={{
                  className: "bg-accent-soft text-accent hover:bg-accent-soft",
                }}
              >
                <Icon className="mt-0.5 h-4 w-4 shrink-0" />
                <span className="min-w-0">
                  <span className="block text-xs font-semibold">{item.label}</span>
                  <span className="block text-[10px] text-muted group-hover:text-muted">
                    {item.caption}
                  </span>
                </span>
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-line p-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Config
            </span>
            {config.dirty ? <Badge tone="warn">unsaved</Badge> : null}
          </div>
          <div className="truncate text-xs font-medium" title={config.configPath ?? ""}>
            {config.configPath ? basename(config.configPath) : "No project open"}
          </div>
          <div className="mt-1 truncate text-[10px] text-muted" title={config.configPath ?? ""}>
            {config.configPath ?? "Create or open one in Document"}
          </div>
          {config.raw ? (
            <div className="mt-2 flex flex-wrap gap-1">
              <Badge>{config.raw.name || "untitled"}</Badge>
              <Badge>v{config.raw.version ?? 1}</Badge>
              <Badge>{config.fields.length} fields</Badge>
            </div>
          ) : null}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex shrink-0 items-center gap-3 border-b border-line bg-panel px-4 py-2.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-semibold">{step.label}</h1>
              {config.dirty ? <Badge tone="warn">unsaved</Badge> : null}
              {!config.valid ? <Badge tone="bad">invalid config</Badge> : null}
            </div>
            <p className="truncate text-[11px] text-muted">{step.caption}</p>
          </div>

          <div className="ml-auto flex items-center gap-2">
            <div className="hidden max-w-[320px] truncate text-[11px] text-muted md:block" title={config.configPath ?? ""}>
              {config.configPath ?? "no config"}
            </div>
            <Button size="sm" variant="ghost" onClick={() => void reload()} title="Reload config from disk">
              <RotateCcw className="h-3.5 w-3.5" />
              Reload
            </Button>
            <Button
              size="sm"
              variant="primary"
              onClick={() => void save()}
              disabled={!config.dirty || !config.configPath}
              title="Save config (Ctrl/Cmd+S)"
            >
              <Save className="h-3.5 w-3.5" />
              Save
            </Button>
          </div>
        </header>

        <nav className="flex shrink-0 gap-1 overflow-x-auto border-b border-line bg-panel px-2 py-1.5 lg:hidden">
          {steps.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              search={linkSearch}
              className="shrink-0 rounded-md px-2 py-1 text-[11px] font-medium text-muted hover:bg-slate-50"
              activeProps={{ className: "bg-accent-soft text-accent" }}
            >
              {item.label}
            </Link>
          ))}
        </nav>

        {config.error ? (
          <div className="flex items-center gap-2 border-b border-bad/20 bg-bad-soft px-4 py-2 text-xs text-bad">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{config.error}</span>
          </div>
        ) : null}

        {!config.valid && config.validationError ? (
          <div className="flex items-center gap-2 border-b border-bad/20 bg-bad-soft px-4 py-2 text-xs text-bad">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate" title={config.validationError}>
              {config.validationError}
            </span>
          </div>
        ) : null}

        <main className={cn("min-h-0 flex-1 overflow-auto p-3")}>{children}</main>
      </div>

      <Toaster position="top-right" richColors closeButton />
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <ConfigProvider>
      <Shell>{children}</Shell>
    </ConfigProvider>
  );
}
