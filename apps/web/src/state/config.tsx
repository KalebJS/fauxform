import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useRouterState } from "@tanstack/react-router";
import { toast } from "sonner";

import { api } from "@/api/client";
import type {
  ConfigRaw,
  ConfigResponse,
  FieldConfig,
  ParseFallback,
  ParsePolicy,
  PiiConfig,
  PreprocessConfig,
  RecognitionConfig,
  ReferenceConfig,
} from "@/api/types";
import {
  addConfigPageType,
  buildSavePayload,
  cloneField,
  pageTypes as configPageTypes,
  parsePolicyFor,
  removeConfigPageType,
  renameConfigPageType,
  setConfigPageTypePage,
  setConfigParseFallback,
  setConfigParsePolicy,
} from "@/lib/config";

type ConfigContextValue = {
  loading: boolean;
  error: string | null;
  raw: ConfigRaw | null;
  fields: FieldConfig[];
  dirty: boolean;
  configPath: string | null;
  valid: boolean;
  validationError: string | null;
  pageTypes: [string, number][];
  selected: number;
  select: (index: number) => void;
  updateField: (index: number, patch: Partial<FieldConfig>) => void;
  updateReference: (patch: Partial<ReferenceConfig>) => void;
  updateRecognition: (patch: Partial<RecognitionConfig>) => void;
  updatePreprocess: (patch: Partial<PreprocessConfig>) => void;
  updatePii: (patch: Partial<PiiConfig>) => void;
  updateParsePolicy: (pageType: string, patch: Partial<ParsePolicy> | null) => void;
  updateParseFallback: (patch: Partial<ParseFallback>) => void;
  addPageType: (name: string, page: number) => void;
  renamePageType: (from: string, to: string) => void;
  setPageTypePage: (name: string, page: number) => void;
  removePageType: (name: string) => void;
  addField: (field: FieldConfig) => void;
  deleteField: (index: number) => void;
  duplicateField: (index: number) => void;
  clearFields: () => void;
  sortFields: () => void;
  save: (path?: string | null) => Promise<string>;
  reload: () => Promise<void>;
};

const ConfigContext = createContext<ConfigContextValue | null>(null);

function stripResponse(config: ConfigResponse): ConfigRaw {
  const { path: _path, valid: _valid, validation_error: _validationError, ...raw } = config;
  return raw;
}

export function ConfigProvider({ children }: { children: ReactNode }) {
  const configParam = useRouterState({
    select: (state) => (state.location.search as { config?: string }).config,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [raw, setRaw] = useState<ConfigRaw | null>(null);
  const [fields, setFields] = useState<FieldConfig[]>([]);
  const [dirty, setDirty] = useState(false);
  const [configPath, setConfigPath] = useState<string | null>(null);
  const [valid, setValid] = useState(true);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [selected, setSelected] = useState(-1);

  const loadedPathRef = useRef<string | null>(null);
  const hasLoadedRef = useRef(false);
  const loadSeq = useRef(0);
  const fieldsRef = useRef(fields);
  fieldsRef.current = fields;

  const load = useCallback(async (path: string | null) => {
    const seq = ++loadSeq.current;
    setLoading(true);
    setError(null);
    try {
      const response = await api.config(path);
      if (seq !== loadSeq.current) return;
      if (!response.path) {
        // The API has no active config (and none was requested): show the
        // new-project flow instead of an invented, unsaveable "untitled" raw.
        setRaw(null);
        fieldsRef.current = [];
        setFields([]);
        setConfigPath(null);
        setValid(true);
        setValidationError(null);
        setDirty(false);
        setSelected(-1);
        loadedPathRef.current = null;
        hasLoadedRef.current = true;
        return;
      }
      const loadedFields = Array.isArray(response.fields) ? response.fields : [];
      setRaw(stripResponse(response));
      fieldsRef.current = loadedFields;
      setFields(loadedFields);
      setConfigPath(response.path);
      setValid(response.valid !== false);
      setValidationError(response.validation_error ?? null);
      setDirty(false);
      setSelected(-1);
      loadedPathRef.current = response.path;
      hasLoadedRef.current = true;
    } catch (err) {
      if (seq !== loadSeq.current) return;
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      toast.error(message);
    } finally {
      if (seq === loadSeq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (configParam) {
      if (loadedPathRef.current === configParam) return;
      void load(configParam);
      return;
    }
    if (!hasLoadedRef.current) void load(null);
  }, [configParam, load]);

  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  const updateField = useCallback((index: number, patch: Partial<FieldConfig>) => {
    setFields((previous) => {
      const next = previous.map((field, candidate) =>
        candidate === index ? { ...field, ...patch } : field,
      );
      fieldsRef.current = next;
      return next;
    });
    setDirty(true);
  }, []);

  const updateReference = useCallback((patch: Partial<ReferenceConfig>) => {
    setRaw((previous) => {
      if (!previous) return previous;
      const reference = { ...previous.reference, ...patch };
      for (const key of Object.keys(reference)) {
        if (reference[key] === undefined) delete reference[key];
      }
      return { ...previous, reference };
    });
    setDirty(true);
  }, []);

  const updateRecognition = useCallback((patch: Partial<RecognitionConfig>) => {
    setRaw((previous) => {
      if (!previous) return previous;
      const next = { ...(previous.recognition ?? {}), ...patch };
      for (const key of Object.keys(next)) {
        if (next[key as keyof RecognitionConfig] === undefined) delete next[key];
      }
      return { ...previous, recognition: next };
    });
    setDirty(true);
  }, []);

  const updatePreprocess = useCallback((patch: Partial<PreprocessConfig>) => {
    setRaw((previous) => {
      if (!previous) return previous;
      const next = { ...(previous.preprocess ?? {}), ...patch };
      for (const key of Object.keys(next)) {
        if (next[key as keyof PreprocessConfig] === undefined) delete next[key];
      }
      return { ...previous, preprocess: next };
    });
    setDirty(true);
  }, []);

  const updatePii = useCallback((patch: Partial<PiiConfig>) => {
    setRaw((previous) => {
      if (!previous) return previous;
      const next = { ...(previous.pii ?? {}), ...patch };
      for (const key of Object.keys(next)) {
        if (next[key as keyof PiiConfig] === undefined) delete next[key];
      }
      return { ...previous, pii: next };
    });
    setDirty(true);
  }, []);

  const updateParsePolicy = useCallback(
    (pageType: string, patch: Partial<ParsePolicy> | null) => {
      if (patch === null && !parsePolicyFor(raw, pageType)) return;
      setRaw((previous) => {
        if (!previous) return previous;
        // Editing an existing policy keeps its unknown/unset keys; `null`
        // removes the policy and returns the page type to static parsing.
        return setConfigParsePolicy(previous, pageType, patch);
      });
      setDirty(true);
    },
    [raw],
  );

  const updateParseFallback = useCallback((patch: Partial<ParseFallback>) => {
    setRaw((previous) =>
      previous ? setConfigParseFallback(previous, patch) : previous,
    );
    setDirty(true);
  }, []);

  const addPageType = useCallback(
    (name: string, page: number) => {
      const pageType = name.trim();
      const pages = raw?.reference?.pages ?? {};
      if (
        !raw ||
        !pageType ||
        pageType in pages ||
        !Number.isInteger(page) ||
        page < 1
      ) {
        return;
      }
      setRaw((previous) =>
        previous ? addConfigPageType(previous, pageType, page) : previous,
      );
      setDirty(true);
    },
    [raw],
  );

  const renamePageType = useCallback(
    (from: string, to: string) => {
      const name = to.trim();
      const pages = raw?.reference?.pages ?? {};
      if (
        !raw ||
        from === name ||
        !name ||
        !(from in pages) ||
        name in pages
      ) {
        return;
      }
      setRaw((previous) =>
        previous ? renameConfigPageType(previous, from, name) : previous,
      );
      const previousFields = fieldsRef.current;
      const nextFields = previousFields.map((field) =>
        field.page_type === from ? { ...field, page_type: name } : field,
      );
      fieldsRef.current = nextFields;
      setFields(nextFields);
      setDirty(true);
    },
    [raw],
  );

  const setPageTypePage = useCallback(
    (name: string, page: number) => {
      const pages = raw?.reference?.pages ?? {};
      if (
        !raw ||
        !(name in pages) ||
        !Number.isInteger(page) ||
        page < 1 ||
        Number(pages[name]) === page
      ) {
        return;
      }
      setRaw((previous) =>
        previous ? setConfigPageTypePage(previous, name, page) : previous,
      );
      setDirty(true);
    },
    [raw],
  );

  const removePageType = useCallback(
    (name: string) => {
      const pages = raw?.reference?.pages ?? {};
      if (!raw || !(name in pages) || Object.keys(pages).length <= 1) return;
      const previousFields = fieldsRef.current;
      const nextFields = previousFields.filter(
        (field) => field.page_type !== name,
      );
      setRaw((previous) =>
        previous ? removeConfigPageType(previous, name) : previous,
      );
      if (nextFields.length !== previousFields.length) {
        fieldsRef.current = nextFields;
        setFields(nextFields);
        setSelected((previous) => {
          if (previous < 0) return previous;
          const selectedField = previousFields[previous];
          if (!selectedField || selectedField.page_type === name) return -1;
          return nextFields.indexOf(selectedField);
        });
      }
      setDirty(true);
    },
    [raw],
  );

  const addField = useCallback((field: FieldConfig) => {
    const next = [...fieldsRef.current, field];
    fieldsRef.current = next;
    setFields(next);
    setSelected(next.length - 1);
    setDirty(true);
  }, []);

  const deleteField = useCallback((index: number) => {
    const next = fieldsRef.current.filter((_, candidate) => candidate !== index);
    fieldsRef.current = next;
    setFields(next);
    setSelected((previous) => {
      if (previous === index) return -1;
      if (previous > index) return previous - 1;
      return previous;
    });
    setDirty(true);
  }, []);

  const duplicateField = useCallback((index: number) => {
    const previous = fieldsRef.current;
    const source = previous[index];
    if (!source) return;
    const next = [...previous];
    next.splice(index + 1, 0, cloneField(source, previous));
    fieldsRef.current = next;
    setFields(next);
    setSelected(index + 1);
    setDirty(true);
  }, []);

  const clearFields = useCallback(() => {
    fieldsRef.current = [];
    setFields([]);
    setSelected(-1);
    setDirty(true);
  }, []);

  const sortFields = useCallback(() => {
    const previous = fieldsRef.current;
    const selectedField = selected >= 0 ? previous[selected] : undefined;
    const next = [...previous];
    next.sort((a, b) => {
      const ay = Number(a.box?.[1] ?? 0);
      const by = Number(b.box?.[1] ?? 0);
      if (ay !== by) return ay - by;
      return Number(a.box?.[0] ?? 0) - Number(b.box?.[0] ?? 0);
    });
    fieldsRef.current = next;
    setFields(next);
    setSelected(selectedField ? next.indexOf(selectedField) : -1);
    setDirty(true);
  }, [selected]);

  const save = useCallback(
    async (path?: string | null) => {
      if (!raw) throw new Error("No config loaded");
      const target = path ?? configPath;
      if (!target) throw new Error("No config path — open a config first");
      const response = await api.saveConfig(target, buildSavePayload(raw, fields));
      setConfigPath(response.path);
      setDirty(false);
      loadedPathRef.current = response.path;
      toast.success(`Saved ${response.path}`);
      return response.path;
    },
    [configPath, fields, raw],
  );

  const reload = useCallback(async () => {
    await load(configPath);
  }, [configPath, load]);

  const value = useMemo<ConfigContextValue>(() => {
    return {
      loading,
      error,
      raw,
      fields,
      dirty,
      configPath,
      valid,
      validationError,
      pageTypes: raw ? configPageTypes(raw) : [],
      selected,
      select: setSelected,
      updateField,
      updateReference,
      updateRecognition,
      updatePreprocess,
      updatePii,
      updateParsePolicy,
      updateParseFallback,
      addPageType,
      renamePageType,
      setPageTypePage,
      removePageType,
      addField,
      deleteField,
      duplicateField,
      clearFields,
      sortFields,
      save,
      reload,
    };
  }, [
    loading,
    error,
    raw,
    fields,
    dirty,
    configPath,
    valid,
    validationError,
    selected,
    updateField,
    updateReference,
    updateRecognition,
    updatePreprocess,
    updatePii,
    updateParsePolicy,
    updateParseFallback,
    addPageType,
    renamePageType,
    setPageTypePage,
    removePageType,
    addField,
    deleteField,
    duplicateField,
    clearFields,
    sortFields,
    save,
    reload,
  ]);

  return <ConfigContext.Provider value={value}>{children}</ConfigContext.Provider>;
}

export function useConfig(): ConfigContextValue {
  const context = useContext(ConfigContext);
  if (!context) throw new Error("useConfig must be used inside ConfigProvider");
  return context;
}
