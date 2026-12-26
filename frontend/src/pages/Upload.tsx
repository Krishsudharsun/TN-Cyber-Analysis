import { useState } from "react";
import { Link } from "react-router-dom";
import { api, message } from "../api";
import { useGet } from "../hooks";
import { Table } from "../ui";

type Preview = { columns: string[]; header: string[]; sample: string[][]; rows: number };
type Mapping = {
  complaint_id: string;
  additional_info: string;
  date: string;
  suspect_details: string[];
};
type Result = {
  loaded: number;
  skipped: number;
  failed: number;
  errors: { row: number; reason: string }[];
};

const FIELDS = [
  ["complaint_id", "Complaint ID (required)", /complaint.*(id|no)|ack/i],
  ["additional_info", "Crime Additional Information (required)", /additional|descri|info/i],
  ["date", "Date", /date/i],
] as const;

function guess(columns: string[]): Mapping {
  const find = (pattern: RegExp) => columns.find((c) => pattern.test(c)) ?? "";
  return {
    complaint_id: find(FIELDS[0][2]),
    additional_info: find(FIELDS[1][2]),
    date: find(FIELDS[2][2]),
    suspect_details: columns.filter((c) => /suspect/i.test(c)),
  };
}

export function Upload() {
  const saved = useGet<{ name: string; mapping: Mapping }[]>("/mappings");
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState<Preview>();
  const [mapping, setMapping] = useState<Mapping>(guess([]));
  const [saveAs, setSaveAs] = useState("");
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function choose(next?: File) {
    setFile(next);
    setPreview(undefined);
    setResult(undefined);
    setError("");
    if (!next) return;
    const body = new FormData();
    body.set("file", next);
    setBusy(true);
    try {
      const data = await api<Preview>("/uploads/preview", { method: "POST", body });
      setPreview(data);
      setMapping(guess(data.columns));
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
  }

  async function load() {
    const body = new FormData();
    body.set("file", file!);
    body.set("mapping", JSON.stringify(mapping));
    body.set("save_as", saveAs);
    setBusy(true);
    setError("");
    try {
      setResult(await api<Result>("/uploads", { method: "POST", body }));
      setPreview(undefined);
      saved.reload();
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
  }

  const columns = preview?.columns ?? [];
  return (
    <>
      <h1>Upload complaints</h1>
      <section className="card">
        <label>
          Daily XLSX or CSV file
          <input type="file" accept=".xlsx,.csv" onChange={(e) => void choose(e.target.files?.[0])} />
        </label>
        {busy && <p className="muted">Working…</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </section>

      {preview && (
        <section className="card">
          <h2>Column mapping ({preview.rows} rows)</h2>
          {!!saved.data?.length && (
            <label>
              Use a saved mapping
              <select
                defaultValue=""
                onChange={(e) => {
                  const found = saved.data?.find((m) => m.name === e.target.value);
                  if (!found) return;
                  setMapping({
                    ...found.mapping,
                    date: found.mapping.date ?? "",
                    suspect_details: (found.mapping.suspect_details ?? []).filter((c) =>
                      columns.includes(c),
                    ),
                  });
                }}
              >
                <option value="">Automatic</option>
                {saved.data.map((m) => (
                  <option key={m.name}>{m.name}</option>
                ))}
              </select>
            </label>
          )}
          <div className="grid">
            {FIELDS.map(([key, title]) => (
              <label key={key}>
                {title}
                <select
                  value={mapping[key]}
                  onChange={(e) => setMapping({ ...mapping, [key]: e.target.value })}
                >
                  <option value="">Not mapped</option>
                  {columns.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <fieldset>
            <legend>Suspect detail columns</legend>
            {columns.map((c) => (
              <label className="check" key={c}>
                <input
                  type="checkbox"
                  checked={mapping.suspect_details.includes(c)}
                  onChange={(e) =>
                    setMapping({
                      ...mapping,
                      suspect_details: e.target.checked
                        ? [...mapping.suspect_details, c]
                        : mapping.suspect_details.filter((x) => x !== c),
                    })
                  }
                />
                {c}
              </label>
            ))}
          </fieldset>
          <Table head={preview.header.map((h, i) => h || `(column ${i + 1})`)}>
            {preview.sample.map((row, i) => (
              <tr key={i}>
                {preview.header.map((_, j) => (
                  <td key={j}>{row[j]}</td>
                ))}
              </tr>
            ))}
          </Table>
          <label>
            Save this mapping as (optional)
            <input value={saveAs} maxLength={64} onChange={(e) => setSaveAs(e.target.value)} />
          </label>
          <button
            className="primary"
            disabled={busy || !mapping.complaint_id || !mapping.additional_info}
            onClick={load}
          >
            Load complaints
          </button>
        </section>
      )}

      {result && (
        <section className="card" role="status">
          <h2>Upload finished</h2>
          <p>
            Loaded {result.loaded}, skipped {result.skipped} duplicates, failed {result.failed}.
          </p>
          {result.errors.length > 0 && (
            <Table head={["Row", "Problem"]}>
              {result.errors.map((e) => (
                <tr key={e.row}>
                  <td>{e.row}</td>
                  <td>{e.reason}</td>
                </tr>
              ))}
            </Table>
          )}
          <Link to="/indicators">View indicators</Link>
        </section>
      )}
    </>
  );
}
