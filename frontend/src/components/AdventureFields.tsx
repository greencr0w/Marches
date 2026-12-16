import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useAdventureFields } from "../lib/queries";
import type { AdventureFieldDef, AttrValue } from "../lib/types";
import { ErrorText } from "./ui";

const lbl = "text-xs font-semibold text-ink-500 uppercase";

export function formatFieldValue(
  d: AdventureFieldDef,
  v: AttrValue | undefined,
): string {
  if (v === undefined || v === "") return "—";
  if (d.kind === "boolean") return v ? "Yes" : "No";
  if (d.kind === "number" && d.max_value !== null && d.min_value !== null)
    return `${v} of ${d.max_value}`;
  return String(v);
}

/** Admin settings: define typed adventure fields such as danger level or region. */
export function AdventureFieldEditor({ cid }: { cid: string }) {
  const defs = useAdventureFields(cid).data ?? [];
  const inv = [["adventure-fields", cid]];
  const blank = {
    label: "",
    kind: "number" as AdventureFieldDef["kind"],
    options: "",
    min: "",
    max: "",
    required: false,
    dm_only: false,
  };
  const [n, setN] = useState(blank);
  const add = useAction(
    () =>
      api.post(`/campaigns/${cid}/adventure-fields`, {
        key:
          n.label
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, "_")
            .replace(/^_|_$/g, "") || "field",
        label: n.label,
        kind: n.kind,
        options: n.options
          .split(",")
          .map((o) => o.trim())
          .filter(Boolean),
        min_value: n.kind === "number" && n.min !== "" ? +n.min : null,
        max_value: n.kind === "number" && n.max !== "" ? +n.max : null,
        required: n.required,
        dm_only: n.dm_only,
        position: defs.length,
      }),
    inv,
  );
  const patch = useAction(
    ({ id, body }: { id: string; body: Partial<AdventureFieldDef> }) =>
      api.patch(`/adventure-fields/${id}`, body),
    inv,
  );
  const del = useAction(
    (id: string) => api.del(`/adventure-fields/${id}`),
    inv,
  );

  return (
    <section className="card space-y-2">
      <h2 className="text-lg font-semibold">Adventure fields</h2>
      <p className="text-sm text-ink-500">
        Typed details every adventure can carry, such as a danger level from 1
        to 5 or the region it explores. Players can filter the adventure board
        by them. Tags still work for anything informal.
      </p>
      <ul className="divide-y divide-ink-700/10 text-sm">
        {defs.map((d) => (
          <li key={d.id} className="flex flex-wrap items-center gap-2 py-1">
            <span className="flex-1 font-medium">{d.label}</span>
            <span className="text-ink-500">
              {d.kind === "select"
                ? "choice"
                : d.kind === "boolean"
                  ? "yes/no"
                  : d.kind}
              {d.kind === "select" && `: ${d.options.join(", ")}`}
              {d.kind === "number" &&
                (d.min_value !== null || d.max_value !== null) &&
                ` ${d.min_value ?? "…"}–${d.max_value ?? "…"}`}
              {d.required && " · required"}
              {d.dm_only && " · DMs only"}
            </span>
            {d.kind !== "text" && (
              <label className="flex items-center gap-1 text-xs">
                <input
                  type="checkbox"
                  checked={d.filterable}
                  onChange={(e) =>
                    patch.mutate({
                      id: d.id,
                      body: { filterable: e.target.checked },
                    })
                  }
                />{" "}
                Filter
              </label>
            )}
            <button
              className="text-blood-600"
              onClick={() =>
                window.confirm(
                  `Remove "${d.label}"? Values already on adventures will be hidden.`,
                ) && del.mutate(d.id)
              }
              aria-label={`Remove ${d.label}`}
            >
              ✕
            </button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input
          className="input w-40"
          placeholder="Field name"
          value={n.label}
          onChange={(e) => setN({ ...n, label: e.target.value })}
        />
        <select
          className="input w-28"
          value={n.kind}
          onChange={(e) =>
            setN({ ...n, kind: e.target.value as AdventureFieldDef["kind"] })
          }
        >
          <option value="number">Number</option>
          <option value="select">Choice</option>
          <option value="text">Text</option>
          <option value="boolean">Yes/no</option>
        </select>
        {n.kind === "select" && (
          <input
            className="input w-48"
            placeholder="Options, comma separated"
            value={n.options}
            onChange={(e) => setN({ ...n, options: e.target.value })}
          />
        )}
        {n.kind === "number" && (
          <>
            <input
              className="input w-24"
              type="number"
              placeholder="Lowest"
              value={n.min}
              onChange={(e) => setN({ ...n, min: e.target.value })}
            />
            <input
              className="input w-24"
              type="number"
              placeholder="Highest"
              value={n.max}
              onChange={(e) => setN({ ...n, max: e.target.value })}
            />
          </>
        )}
        <label className="flex items-center gap-1">
          <input
            type="checkbox"
            checked={n.required}
            onChange={(e) => setN({ ...n, required: e.target.checked })}
          />{" "}
          Required
        </label>
        <label className="flex items-center gap-1">
          <input
            type="checkbox"
            checked={n.dm_only}
            onChange={(e) => setN({ ...n, dm_only: e.target.checked })}
          />{" "}
          DMs only
        </label>
        <button
          className="btn"
          disabled={!n.label.trim()}
          onClick={() =>
            add.mutate(undefined, { onSuccess: () => setN(blank) })
          }
        >
          Add field
        </button>
      </div>
      <ErrorText error={add.error ?? patch.error ?? del.error} />
    </section>
  );
}

/** Inputs for each field on the adventure form. */
export function AdventureFieldInputs({
  defs,
  values,
  onChange,
}: {
  defs: AdventureFieldDef[];
  values: Record<string, AttrValue | null>;
  onChange: (v: Record<string, AttrValue | null>) => void;
}) {
  if (!defs.length) return null;
  const set = (k: string, v: AttrValue | null) =>
    onChange({ ...values, [k]: v });
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {defs.map((d) => {
        const label = `${d.label}${d.required ? " *" : ""}${d.dm_only ? " (DMs only)" : ""}`;
        const v = values[d.key];
        if (d.kind === "boolean")
          return (
            <label
              key={d.id}
              className="flex items-center gap-2 self-end text-sm"
            >
              <input
                type="checkbox"
                checked={v === true}
                onChange={(e) => set(d.key, e.target.checked ? true : null)}
              />{" "}
              {label}
            </label>
          );
        return (
          <label key={d.id} className="space-y-1 text-sm">
            <span className={lbl}>{label}</span>
            {d.kind === "select" ? (
              <select
                className="input"
                value={(v as string) ?? ""}
                onChange={(e) => set(d.key, e.target.value || null)}
              >
                <option value="">—</option>
                {d.options.map((o) => (
                  <option key={o}>{o}</option>
                ))}
              </select>
            ) : (
              <input
                className="input"
                type={d.kind === "number" ? "number" : "text"}
                min={d.min_value ?? undefined}
                max={d.max_value ?? undefined}
                value={(v as string | number | null) ?? ""}
                onChange={(e) =>
                  set(
                    d.key,
                    e.target.value === ""
                      ? null
                      : d.kind === "number"
                        ? +e.target.value
                        : e.target.value,
                  )
                }
              />
            )}
          </label>
        );
      })}
    </div>
  );
}

/** The adventure's field values as small labelled chips. */
export function AdventureFieldChips({
  defs,
  values,
}: {
  defs: AdventureFieldDef[];
  values: Record<string, AttrValue>;
}) {
  const shown = defs.filter(
    (d) =>
      values[d.key] !== undefined &&
      values[d.key] !== "" &&
      !(d.kind === "boolean" && values[d.key] === false),
  );
  return (
    <>
      {shown.map((d) => (
        <span
          key={d.key}
          className="badge bg-parchment-200"
          title={d.dm_only ? "Only DMs see this" : undefined}
        >
          {d.kind === "boolean"
            ? d.label
            : `${d.label}: ${formatFieldValue(d, values[d.key])}`}
          {d.dm_only && " 🔒"}
        </span>
      ))}
    </>
  );
}

/** Turn the board's filter controls into API filters. */
export function fieldFilters(
  defs: AdventureFieldDef[],
  f: Record<string, string>,
): string[] {
  const out: string[] = [];
  for (const d of defs) {
    const v = f[d.key];
    if (v === undefined || v === "") continue;
    if (d.kind === "number") {
      const op = f[`${d.key}__op`] ?? "<=";
      out.push(`${d.key}:${op === "=" ? "" : op}${v}`);
    } else out.push(`${d.key}:${v}`);
  }
  return out;
}

/** Filter controls for each filterable field on the adventures board. */
export function AdventureFieldFilters({
  defs,
  value,
  onChange,
}: {
  defs: AdventureFieldDef[];
  value: Record<string, string>;
  onChange: (v: Record<string, string>) => void;
}) {
  const set = (k: string, v: string) => onChange({ ...value, [k]: v });
  return (
    <>
      {defs
        .filter((d) => d.filterable && d.kind !== "text")
        .map((d) => {
          if (d.kind === "number")
            return (
              <span key={d.id} className="flex items-center gap-1">
                <select
                  className="input w-auto"
                  aria-label={`${d.label} comparison`}
                  value={value[`${d.key}__op`] ?? "<="}
                  onChange={(e) => set(`${d.key}__op`, e.target.value)}
                >
                  <option value="<=">{d.label} at most</option>
                  <option value=">=">{d.label} at least</option>
                  <option value="=">{d.label} exactly</option>
                </select>
                <input
                  className="input w-16"
                  type="number"
                  aria-label={d.label}
                  min={d.min_value ?? undefined}
                  max={d.max_value ?? undefined}
                  value={value[d.key] ?? ""}
                  onChange={(e) => set(d.key, e.target.value)}
                />
              </span>
            );
          return (
            <select
              key={d.id}
              className="input w-auto"
              aria-label={d.label}
              value={value[d.key] ?? ""}
              onChange={(e) => set(d.key, e.target.value)}
            >
              <option value="">Any {d.label.toLowerCase()}</option>
              {d.kind === "boolean" ? (
                <>
                  <option value="true">{d.label}: yes</option>
                  <option value="false">{d.label}: no</option>
                </>
              ) : (
                d.options.map((o) => <option key={o}>{o}</option>)
              )}
            </select>
          );
        })}
    </>
  );
}
