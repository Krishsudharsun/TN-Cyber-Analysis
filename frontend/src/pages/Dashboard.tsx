import { useState } from "react";
import { Link } from "react-router-dom";
import { api, message, type IndicatorRow } from "../api";
import { useGet } from "../hooks";
import { Badge, label, Loading, Table } from "../ui";
import type { Overview } from "./Monitoring";
import { QueueTable, type QueueRow } from "./ReviewQueue";

type Summary = {
  complaints: number;
  indicators: number;
  by_status: Record<string, number>;
  by_type: Record<string, number>;
  repeated: IndicatorRow[];
  ai: Record<string, number>;
};
type AIStatus = { online: boolean; enabled: boolean };

export function Dashboard() {
  const summary = useGet<Summary>("/dashboard", 5000);
  const ai = useGet<AIStatus>("/ai/status", 15000);
  const [note, setNote] = useState("");
  const queue = useGet<QueueRow[]>("/reviews/queue", 5000);
  const monitoring = useGet<Overview>("/monitoring", 15000);
  const high = queue.data?.filter((r) => r.level === "High" || r.level === "Critical") ?? [];

  if (!summary.data) return <Loading error={summary.error} />;
  const d = summary.data;
  const waiting = (d.ai.unavailable ?? 0) + (d.ai.needs_review ?? 0) + (d.ai.disabled ?? 0);

  async function rerun() {
    try {
      const result = await api<{ queued: number }>("/ai/rerun", { method: "POST" });
      setNote(`${result.queued} complaints queued for AI.`);
      summary.reload();
    } catch (e) {
      setNote(message(e));
    }
  }

  return (
    <>
      <h1>Dashboard</h1>
      <div className="stats">
        {[
          ["Complaints", d.complaints],
          ["Unique indicators", d.indicators],
          ["Previously reported", d.by_status["Previously Reported"]],
          ["Blacklisted", d.by_status.Blacklisted],
          ["High-risk websites", high.length],
          ["Pending reviews", queue.data?.filter((r) => r.verification === "Pending").length ?? 0],
        ].map(([name, value]) => (
          <div className="card stat" key={name}>
            <span>{name}</span>
            <b>{value}</b>
          </div>
        ))}
      </div>

      {!!monitoring.data?.open_alerts && (
        <section className="card">
          <h2>Alerts</h2>
          <Link to="/monitoring">
            {monitoring.data.open_alerts} changes on monitored sites need a look
          </Link>
        </section>
      )}

      {high.length > 0 && (
        <section className="card">
          <h2>High-risk websites</h2>
          <QueueTable rows={high.slice(0, 10)} />
        </section>
      )}

      <section className="card">
        <h2>AI service</h2>
        <p>
          {!ai.data ? "Checking…" : !ai.data.enabled ? "Turned off" : ai.data.online ? "Online" : "Offline. Regex extraction still works."}
          {d.ai.pending ? ` ${d.ai.pending} complaints waiting.` : ""}
          {waiting ? ` ${waiting} complaints have no AI result.` : ""}
        </p>
        {waiting > 0 && ai.data?.online && <button onClick={rerun}>Run AI again</button>}
        {note && <p className="muted">{note}</p>}
      </section>

      <section className="card">
        <h2>Indicators by type</h2>
        {Object.keys(d.by_type).length === 0 ? (
          <p className="muted">
            Nothing yet. <Link to="/upload">Upload a complaint file.</Link>
          </p>
        ) : (
          <p className="chips">
            {Object.entries(d.by_type).map(([type, count]) => (
              <Link key={type} className="badge" to={`/indicators?type=${type}`}>
                {label(type)}: {count}
              </Link>
            ))}
          </p>
        )}
      </section>

      {d.repeated.length > 0 && (
        <section className="card">
          <h2>Seen in more than one complaint</h2>
          <Table head={["Value", "Type", "Complaints", "Status"]}>
            {d.repeated.map((r) => (
              <tr key={r.id}>
                <td className="value">
                  <Link to={`/indicators/${r.id}`}>{r.value}</Link>
                </td>
                <td>{label(r.type)}</td>
                <td>{r.complaints}</td>
                <td>
                  <Badge text={r.status} />
                </td>
              </tr>
            ))}
          </Table>
        </section>
      )}
    </>
  );
}
