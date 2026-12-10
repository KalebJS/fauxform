import type { PiiConfig } from "@/api/types";
import {
  Card,
  CardHeader,
  Checkbox,
  Field,
  Input,
  Select,
} from "@/components/ui";

type PiiSettingsEditorProps = {
  pii: PiiConfig | undefined;
  onChange: (patch: Partial<PiiConfig>) => void;
};

export function PiiSettingsEditor({ pii, onChange }: PiiSettingsEditorProps) {
  return (
    <Card>
      <CardHeader
        title="PII review"
        description="Detector policy for the pii stage and the run-time review queue. Acceptance is always explicit."
      />
      <div className="flex flex-col gap-3 p-4">
        <div className="grid grid-cols-2 gap-2">
          <Field label="Detector">
            <Select
              aria-label="PII detector"
              value={pii?.detector ?? "forms"}
              onChange={(event) => onChange({ detector: event.target.value })}
            >
              <option value="forms">forms (labels + regex)</option>
              <option value="regex">regex (structured patterns)</option>
              <option value="presidio">presidio (optional extra)</option>
            </Select>
          </Field>
          <Field label="Language">
            <Input
              aria-label="PII language"
              value={String(pii?.language ?? "en")}
              spellCheck={false}
              onChange={(event) => onChange({ language: event.target.value })}
            />
          </Field>
          <Field label="Model">
            <Input
              aria-label="PII model"
              placeholder="optional spaCy model"
              value={String(pii?.model ?? "")}
              spellCheck={false}
              onChange={(event) =>
                onChange({ model: event.target.value || undefined })
              }
            />
          </Field>
          <Field label="Min confidence">
            <Input
              aria-label="PII min confidence"
              type="number"
              min={0}
              max={1}
              step={0.05}
              value={pii?.min_confidence == null ? "" : String(pii.min_confidence)}
              onChange={(event) => {
                const raw = event.target.value;
                if (raw === "") {
                  onChange({ min_confidence: undefined });
                  return;
                }
                const parsed = Number(raw);
                if (Number.isFinite(parsed)) onChange({ min_confidence: parsed });
              }}
            />
          </Field>
          <Field
            label="Entity match threshold"
            hint="Fuzzy name/organization threshold for cross-page entity suggestions."
          >
            <Input
              aria-label="PII entity match threshold"
              type="number"
              min={0}
              max={1}
              step={0.05}
              value={String(pii?.entity_match_threshold ?? 0.8)}
              onChange={(event) => {
                const raw = event.target.value;
                if (raw === "") {
                  onChange({ entity_match_threshold: undefined });
                  return;
                }
                const parsed = Number(raw);
                if (Number.isFinite(parsed)) {
                  onChange({ entity_match_threshold: parsed });
                }
              }}
            />
          </Field>
        </div>
        <Checkbox
          label="Scan on run (queue only)"
          checked={pii?.scan_on_run ?? false}
          onChange={(checked) => onChange({ scan_on_run: checked })}
        />
        <p className="text-[11px] leading-4 text-muted">
          Scanning writes candidates to <code>pii_queue.jsonl</code> and the manifest;
          nothing is masked until rows are accepted in Review → PII queue.
        </p>
      </div>
    </Card>
  );
}
