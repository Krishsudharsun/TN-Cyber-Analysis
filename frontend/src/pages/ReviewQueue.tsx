import { Link } from "react-router-dom";
import { useGet } from "../hooks";
import { Badge, Loading, Table } from "../ui";
import { LevelBadge } from "./RiskReview";

export type QueueRow = {
  indicator_id: number;
  value: string;
  percentage: number | null;
  level: string;
  verification: string;
  failure_reason: string;
};

export function QueueTable({ rows }: { rows: QueueRow[] }) {
  return (
    <Table head={["Website", "Risk", "Level", "Review", "Visit problem"]}>
      {rows.map((r) => (
        <tr key={r.indicator_id}>
          <td className="value">
            <Link to={`/indicators/${r.indicator_id}`}>{r.value}</Link>
          </td>
          <td>{r.percentage === null ? "Unknown" : `${r.percentage}%`}</td>
          <td>
            <LevelBadge level={r.level} />
          </td>
          <td>
            <Badge text={r.verification} />
          </td>
          <td>{r.failure_reason}</td>
        </tr>
      ))}
    </Table>
  );
}

export function ReviewQueue() {
  const queue = useGet<QueueRow[]>("/reviews/queue", 5000);
  return (
    <>
      <h1>Review queue</h1>
      {!queue.data ? (
        <Loading error={queue.error} />
      ) : queue.data.length === 0 ? (
        <p className="muted">No visited websites yet.</p>
      ) : (
        <QueueTable rows={queue.data} />
      )}
    </>
  );
}
