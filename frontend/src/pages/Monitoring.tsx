import { useState } from "react";
import { Link } from "react-router-dom";
import { api, message } from "../api";
import { useGet } from "../hooks";
import { Loading, Table } from "../ui";

export type Overview = {
  interval_hours: number;
  open_alerts: number;
  watch: { indicator_id: number; value: string; checked_at: string; availability: string }[];
  alerts: {
    id: number;
    indicator_id: number;
    value: string;
    change: string;
    old_value: string;
    new_value: string;
    time: string;
    acknowledged_by: string;
  }[];
};

const utc = (time: string) => (time ? time.slice(0, 19).replace("T", " ") : "Not yet");

export function Monitoring() {
  const data = useGet<Overview>("/monitoring", 5000);
  const [note, setNote] = useState("");

  async function act(path: string, method: string, done: string) {
    try {
      await api(path, { method });
      setNote(done);
      data.reload();
    } catch (e) {
      setNote(message(e));
    }
  }

  const d = data.data;
  if (!d) return <Loading error={data.error} />;
  return (
    <>
      <h1>Monitoring</h1>
      {note && <p role="status">{note}</p>}
      <section className="card">
        <h2>Watch list</h2>
        <p className="muted">
          Checked every {d.interval_hours} hours while the app is running. Add a website from its
          indicator page.
        </p>
        <Table head={["Website", "Last checked (UTC)", "Availability", ""]}>
          {d.watch.map((w) => (
            <tr key={w.indicator_id}>
              <td className="value">
                <Link to={`/indicators/${w.indicator_id}`}>{w.value}</Link>
              </td>
              <td>{utc(w.checked_at)}</td>
              <td>{w.availability}</td>
              <td>
                <button
                  onClick={() =>
                    void act(`/indicators/${w.indicator_id}/check`, "POST", "Check queued.")
                  }
                >
                  Check now
                </button>{" "}
                <button
                  onClick={() =>
                    void act(`/indicators/${w.indicator_id}/watch`, "DELETE", "Removed.")
                  }
                >
                  Remove
                </button>
              </td>
            </tr>
          ))}
        </Table>
      </section>

      <section className="card">
        <h2>Alerts ({d.open_alerts} open)</h2>
        {d.alerts.length === 0 ? (
          <p className="muted">No changes recorded.</p>
        ) : (
          <Table head={["Time (UTC)", "Website", "Changed", "Old", "New", ""]}>
            {d.alerts.map((a) => (
              <tr key={a.id}>
                <td>{utc(a.time)}</td>
                <td className="value">
                  <Link to={`/indicators/${a.indicator_id}`}>{a.value}</Link>
                </td>
                <td>{a.change}</td>
                <td className="value">{a.old_value || "None"}</td>
                <td className="value">{a.new_value || "None"}</td>
                <td>
                  {a.acknowledged_by ? (
                    <span className="muted">Seen by {a.acknowledged_by}</span>
                  ) : (
                    <button
                      onClick={() =>
                        void act(`/alerts/${a.id}/acknowledge`, "POST", "Acknowledged.")
                      }
                    >
                      Acknowledge
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </section>
    </>
  );
}
