import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, message } from "../api";
import { useGet } from "../hooks";
import { Badge, Loading, Table } from "../ui";

type Flag = {
  code: string;
  title: string;
  weight: number;
  kind: string;
  origin: string;
  state: "found" | "not_found" | "not_applicable";
  reason: string;
  source: string;
};
type Assessment = {
  verification: string;
  risk: null | {
    percentage: number | null;
    payment_percentage: number | null;
    level: string;
    rule_version: number;
    flags: Flag[];
    flags_found: number;
    applicable: number;
    weight_found: number;
    weight_applicable: number;
    anonymous: string;
    suspicious: string;
    unauthorised_gateway: string;
  };
  payments: {
    id: number;
    mode: string;
    identifier: string;
    gateway: string;
    detail: string;
    source: string;
  }[];
  ai: {
    status: string;
    website_type: string;
    fraud_type: string;
    confidence: number | null;
    reasons: string[];
    model: string;
  };
  reviews: {
    id: number;
    decision: string;
    status: string;
    officer: string;
    time: string;
    remarks: string;
    action: string;
    website_type: string;
    fraud_type: string;
  }[];
};
type Config = { website_types: string[]; fraud_types: string[] };

const percent = (value: number | null) => (value === null ? "Unknown" : `${value}%`);
const STATE = { found: "Found", not_found: "Not found", not_applicable: "Not checked" };

export const LevelBadge = ({ level }: { level: string }) => (
  <span
    className={`badge ${
      { Critical: "danger", High: "danger", Medium: "warn", Low: "ok" }[level] ?? ""
    }`}
  >
    {level}
  </span>
);

export function RiskReview({ websiteId }: { websiteId: number }) {
  const data = useGet<Assessment>(`/websites/${websiteId}/assessment`, 4000);
  const config = useGet<Config>("/rules");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [decision, setDecision] = useState("modify");
  const navigate = useNavigate();
  // Only the answers changed in this form; earlier officer answers are kept underneath.
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const d = data.data;
  if (!d) return <Loading error={data.error} />;

  const answerFor = (f: Flag) =>
    answers[f.code] ?? (f.source === "officer" ? (f.state === "found" ? "yes" : "no") : "");

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      data.reload();
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    const flags = Object.fromEntries(
      (d!.risk?.flags ?? [])
        .filter((f) => answerFor(f))
        .map((f) => [f.code, answerFor(f) === "yes"]),
    );
    void run(async () => {
      await api(`/websites/${websiteId}/reviews`, { method: "POST", json: { ...form, flags } });
      setAnswers({});
    });
  }

  function upload(input: HTMLInputElement) {
    const file = input.files?.[0];
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    void run(() => api(`/websites/${websiteId}/evidence`, { method: "POST", body }));
    input.value = "";
  }

  const r = d.risk;
  return (
    <>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section className="card">
        <h2>
          Risk: {r ? percent(r.percentage) : "Not scored"} {r && <LevelBadge level={r.level} />}
        </h2>
        {r ? (
          <>
            <p>
              Payment risk {percent(r.payment_percentage)} · {r.flags_found} flags found out of{" "}
              {r.applicable} checked · weighted score {r.weight_found} of {r.weight_applicable} ·
              rule version {r.rule_version}
            </p>
            <p>
              Anonymous payment: <b>{r.anonymous}</b> · Suspicious payment: <b>{r.suspicious}</b> ·
              Unauthorised gateway: <b>{r.unauthorised_gateway}</b>
            </p>
            <Table head={["Flag", "Weight", "Result", "Reason", "Officer check"]}>
              {r.flags.map((f) => (
                <tr key={f.code}>
                  <td>
                    {f.title}
                    {f.origin === "Proposed" && <span className="badge">proposed</span>}
                  </td>
                  <td>{f.weight}</td>
                  <td>
                    <span className={`badge ${f.state === "found" ? "danger" : ""}`}>
                      {STATE[f.state]}
                    </span>
                  </td>
                  <td>{f.reason}</td>
                  <td>
                    <select
                      aria-label={`Officer check: ${f.title}`}
                      value={answerFor(f)}
                      onChange={(e) => setAnswers({ ...answers, [f.code]: e.target.value })}
                    >
                      <option value="">Automatic</option>
                      <option value="yes">Yes</option>
                      <option value="no">No</option>
                    </select>
                  </td>
                </tr>
              ))}
            </Table>
            <p className="muted">Officer checks take effect when you save the review.</p>
          </>
        ) : (
          <p className="muted">This visit has not been scored yet.</p>
        )}
        <button
          disabled={busy}
          onClick={() =>
            void run(() => api(`/websites/${websiteId}/assess`, { method: "POST" }))
          }
        >
          {busy ? "Working…" : "Run analysis again"}
        </button>
      </section>

      <section className="card">
        <h2>Payment modes</h2>
        {d.payments.length === 0 ? (
          <p className="muted">None seen on the page.</p>
        ) : (
          <Table head={["Mode", "Identifier / gateway", "Seen in", "Evidence"]}>
            {d.payments.map((p) => (
              <tr key={p.id}>
                <td>{p.mode}</td>
                <td className="value">{p.identifier || p.gateway}</td>
                <td>{p.source}</td>
                <td className="value">{p.detail}</td>
              </tr>
            ))}
          </Table>
        )}
      </section>

      <section className="card">
        <h2>
          Officer review <Badge text={d.verification} />
        </h2>
        <p>
          <b>AI recommendation:</b>{" "}
          {d.ai.website_type
            ? `${d.ai.website_type} · ${d.ai.fraud_type} · confidence ${Math.round(
                (d.ai.confidence ?? 0) * 100,
              )}% (${d.ai.model})`
            : `No result (${d.ai.status || "not run"})`}
        </p>
        {d.ai.reasons.length > 0 && <p className="muted">{d.ai.reasons.join("; ")}</p>}

        <p>
          <button
            disabled={busy || d.verification !== "Verified"}
            onClick={() =>
              void run(async () => {
                const notice = await api<{ id: number }>(`/websites/${websiteId}/notices`, {
                  method: "POST",
                });
                navigate(`/notices/${notice.id}`);
              })
            }
          >
            Create notice draft
          </button>{" "}
          {d.verification !== "Verified" && (
            <span className="muted">Available once an officer has verified this website.</span>
          )}
        </p>

        <form onSubmit={submit}>
          <div className="grid">
            <label>
              Decision
              <select name="decision" value={decision} onChange={(e) => setDecision(e.target.value)}>
                <option value="accept" disabled={!d.ai.website_type}>
                  Accept AI result
                </option>
                <option value="modify">Modify / choose category</option>
                <option value="reject">Reject</option>
                <option value="further">Requires further examination</option>
                <option value="benign">Benign / false positive</option>
              </select>
            </label>
            {decision === "modify" && (
              <>
                <label>
                  Website type
                  <select name="website_type" required defaultValue={d.ai.website_type}>
                    <option value="">Choose…</option>
                    {config.data?.website_types.map((t) => <option key={t}>{t}</option>)}
                  </select>
                </label>
                <label>
                  Fraud type
                  <select name="fraud_type" required defaultValue={d.ai.fraud_type}>
                    <option value="">Choose…</option>
                    {config.data?.fraud_types.map((t) => <option key={t}>{t}</option>)}
                  </select>
                </label>
              </>
            )}
            <label>
              Recommended action
              <select name="recommended_action" defaultValue="Verify">
                {["Monitor", "Verify", "Block", "Notice", "Other"].map((a) => (
                  <option key={a}>{a}</option>
                ))}
              </select>
            </label>
          </div>
          <label>
            Remarks
            <textarea name="remarks" rows={3} maxLength={4000} />
          </label>
          <button className="primary" disabled={busy}>
            Save review
          </button>
        </form>

        <label className="spaced">
          Add evidence (PNG, JPG, PDF or TXT, up to 5 MB)
          <input type="file" accept=".png,.jpg,.jpeg,.pdf,.txt" onChange={(e) => upload(e.target)} />
        </label>

        {d.reviews.length > 0 && (
          <Table head={["Time (UTC)", "Officer", "Status", "Category", "Action", "Remarks"]}>
            {d.reviews.map((v) => (
              <tr key={v.id}>
                <td>{v.time.slice(0, 19).replace("T", " ")}</td>
                <td>{v.officer}</td>
                <td>{v.status}</td>
                <td>{[v.website_type, v.fraud_type].filter(Boolean).join(" · ")}</td>
                <td>{v.action}</td>
                <td>{v.remarks}</td>
              </tr>
            ))}
          </Table>
        )}
      </section>
    </>
  );
}
