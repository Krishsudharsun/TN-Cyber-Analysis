import type { ReactNode } from "react";

const TONE: Record<string, string> = {
  Blacklisted: "danger",
  "Previously Actioned": "warn",
  "Under Monitoring": "info",
  "Previously Reported": "warn",
  "Whitelisted/Benign": "ok",
  done: "ok",
  pending: "info",
  unavailable: "warn",
  needs_review: "danger",
  Pending: "info",
  Verified: "ok",
  Rejected: "danger",
  "Requires Further Examination": "warn",
  "Benign/False Positive": "ok",
};

export const Badge = ({ text }: { text: string }) => (
  <span className={`badge ${TONE[text] ?? ""}`}>{text.replace("_", " ")}</span>
);

export const label = (type: string) => type.replace("_", " ");

export function Loading({ error }: { error?: string }) {
  return error ? (
    <p className="error" role="alert">
      {error}
    </p>
  ) : (
    <p className="muted">Loading…</p>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Pager(props: {
  page: number;
  total: number;
  size: number;
  onChange: (page: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(props.total / props.size));
  return (
    <div className="pager">
      <button disabled={props.page <= 1} onClick={() => props.onChange(props.page - 1)}>
        Previous
      </button>
      <span>
        Page {props.page} of {pages} ({props.total} records)
      </span>
      <button disabled={props.page >= pages} onClick={() => props.onChange(props.page + 1)}>
        Next
      </button>
    </div>
  );
}
