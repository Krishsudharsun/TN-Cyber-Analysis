import { useState } from "react";
import { api, message } from "../api";
import { useGet } from "../hooks";
import { Loading, Table } from "../ui";

type Rule = {
  code: string;
  title: string;
  weight: number;
  kind: "website" | "payment";
  origin: string;
  enabled: boolean;
};
type Config = {
  version: number;
  rules: Rule[];
  levels: { medium: number; high: number; critical: number };
  website_types: string[];
  fraud_types: string[];
  authorised_gateways: string[];
};

const LISTS = [
  ["website_types", "Website types (one per line)"],
  ["fraud_types", "Fraud types (one per line)"],
  ["authorised_gateways", "Authorised payment gateway domains (one per line)"],
] as const;

export function RulesEditor({ onSaved }: { onSaved: () => void }) {
  const loaded = useGet<Config>("/rules");
  if (!loaded.data) return <Loading error={loaded.error} />;
  return (
    <Editor
      key={loaded.data.version}
      initial={loaded.data}
      onSaved={() => {
        loaded.reload();
        onSaved();
      }}
    />
  );
}

function Editor({ initial, onSaved }: { initial: Config; onSaved: () => void }) {
  const [config, setConfig] = useState(initial);
  const [lists, setLists] = useState(() =>
    Object.fromEntries(LISTS.map(([key]) => [key, initial[key].join("\n")])),
  );
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");

  const change = (code: string, patch: Partial<Rule>) =>
    setConfig({
      ...config,
      rules: config.rules.map((r) => (r.code === code ? { ...r, ...patch } : r)),
    });

  function addFlag() {
    const code = title.toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 40);
    if (code.length < 2 || config.rules.some((r) => r.code === code)) {
      setNote("Enter a new flag name.");
      return;
    }
    const rule: Rule = {
      code,
      title,
      weight: 10,
      kind: "payment",
      origin: "Custom",
      enabled: true,
    };
    setConfig({ ...config, rules: [...config.rules, rule] });
    setTitle("");
    setNote("Flag added. Save to apply.");
  }

  async function save() {
    const parsed = Object.fromEntries(
      LISTS.map(([key]) => [
        key,
        lists[key]
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
      ]),
    );
    try {
      await api("/rules", { method: "PUT", json: { ...config, ...parsed } });
      onSaved();
    } catch (e) {
      setNote(message(e));
    }
  }

  return (
    <>
      <p className="muted">
        Version {config.version}. Saving creates a new version and rescores every website.
      </p>
      <Table head={["On", "Flag", "Type", "Source", "Weight"]}>
        {config.rules.map((r) => (
          <tr key={r.code}>
            <td>
              <input
                type="checkbox"
                aria-label={`Enable ${r.title}`}
                checked={r.enabled}
                onChange={(e) => change(r.code, { enabled: e.target.checked })}
              />
            </td>
            <td>{r.title}</td>
            <td>
              <select
                aria-label={`Type of ${r.title}`}
                value={r.kind}
                onChange={(e) => change(r.code, { kind: e.target.value as Rule["kind"] })}
              >
                <option value="website">Website</option>
                <option value="payment">Payment</option>
              </select>
            </td>
            <td>{r.origin}</td>
            <td>
              <input
                className="narrow"
                type="number"
                min={0}
                max={100}
                aria-label={`Weight of ${r.title}`}
                value={r.weight}
                onChange={(e) => change(r.code, { weight: Number(e.target.value) })}
              />
            </td>
          </tr>
        ))}
      </Table>
      <div className="filters">
        <input
          placeholder="New flag, checked by an officer"
          aria-label="New flag name"
          value={title}
          maxLength={128}
          onChange={(e) => setTitle(e.target.value)}
        />
        <button onClick={addFlag}>Add flag</button>
      </div>
      <div className="grid">
        {(["medium", "high", "critical"] as const).map((key) => (
          <label key={key}>
            {key[0].toUpperCase() + key.slice(1)} starts at (%)
            <input
              type="number"
              min={1}
              max={100}
              value={config.levels[key]}
              onChange={(e) =>
                setConfig({
                  ...config,
                  levels: { ...config.levels, [key]: Number(e.target.value) },
                })
              }
            />
          </label>
        ))}
      </div>
      <div className="grid">
        {LISTS.map(([key, name]) => (
          <label key={key}>
            {name}
            <textarea
              rows={6}
              value={lists[key]}
              onChange={(e) => setLists({ ...lists, [key]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <button className="primary" onClick={() => void save()}>
        Save scoring rules
      </button>
      {note && <p role="status">{note}</p>}
    </>
  );
}
