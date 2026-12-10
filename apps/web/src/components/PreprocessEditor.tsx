import type { PreprocessConfig } from "@/api/types";
import {
  Card,
  CardHeader,
  Checkbox,
  Field,
  Input,
  Select,
} from "@/components/ui";

type PreprocessEditorProps = {
  preprocess: PreprocessConfig | undefined;
  v2: boolean;
  onChange: (patch: Partial<PreprocessConfig>) => void;
};

export function PreprocessEditor({ preprocess, v2, onChange }: PreprocessEditorProps) {
  const margin = preprocess?.margin_pt ?? 6;
  const defaultCrop = v2 ? "content" : "off";

  return (
    <Card>
      <CardHeader
        title="Preprocess"
        description="Orientation, content crop and deskew applied before registration. Changes save with the config."
      />
      <div className="flex flex-col gap-3 p-4">
        <div className="grid grid-cols-2 gap-2">
          <Field label="Crop">
            <Select
              aria-label="Crop mode"
              value={preprocess?.crop ?? defaultCrop}
              onChange={(event) => onChange({ crop: event.target.value })}
            >
              <option value="content">content</option>
              <option value="off">off</option>
            </Select>
          </Field>
          <Field label="Deskew">
            <Select
              aria-label="Deskew mode"
              value={preprocess?.deskew ?? "straighten"}
              onChange={(event) => onChange({ deskew: event.target.value })}
            >
              <option value="straighten">straighten</option>
              <option value="rotate-back">rotate-back</option>
              <option value="off">off</option>
            </Select>
          </Field>
          <Field label="Margin (pt)">
            <Input
              aria-label="Margin in points"
              type="number"
              min={0}
              step={1}
              value={String(margin)}
              onChange={(event) => {
                const raw = event.target.value;
                if (raw === "") {
                  onChange({ margin_pt: undefined });
                  return;
                }
                const parsed = Number(raw);
                if (Number.isFinite(parsed)) onChange({ margin_pt: parsed });
              }}
            />
          </Field>
          <div className="flex flex-col gap-1 pb-1.5">
            <Checkbox
              label="Auto rotate"
              checked={preprocess?.auto_rotate ?? true}
              onChange={(checked) => onChange({ auto_rotate: checked })}
            />
            <Checkbox
              label="Perspective (raster pages)"
              checked={preprocess?.perspective ?? false}
              onChange={(checked) => onChange({ perspective: checked })}
            />
          </div>
        </div>
        <p className="text-[11px] leading-4 text-muted">
          Perspective auto-detects page corners on raster pages; weak detections are
          skipped with a warning. For a manual override, set{" "}
          <code>preprocess.perspective_quad</code> in YAML. Text-layer pages are never
          warped.
        </p>
      </div>
    </Card>
  );
}
