import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, message, type IndicatorRow, type Paged } from "../api";
import { useGet } from "../hooks";
import { Badge, label, Loading, Pager, Table } from "../ui";
import { WebsiteRecord } from "./WebsiteRecord";

export const TYPES = [
  "url", "domain", "email", "phone", "upi", "instagram", "facebook", "telegram",
  "whatsapp", "social_other", "bank_account", "ifsc", "crypto_wallet", "other",
];
const SOCIAL = ["instagram", "facebook", "telegram", "whatsapp", "social_other"];
const VISITABLE = ["domain", "url", ...SOCIAL];
const STATUSES = [
  "New",
  "Previously Reported",
  "Blacklisted",
  "Under Monitoring",
  "Previously Actioned",
  "Whitelisted/Benign",
];

export function Indicators() {
  const [params, setParams] = useSearchParams();
  const page = Number(params.get("page") ?? 1);
  const query = new URLSearchParams(params);
  query.set("page", String(page));
  const list = useGet<Paged<IndicatorRow>>(`/indicators?${query}`);
  const [note, setNote] = useState("");

  async function visitAll() {
    try {
      const result = await api<{ queued: number }>("/visits/unvisited", { method: "POST" });
      setNote(`${result.queued} websites queued for a visit.`);
    } catch (e) {
      setNote(message(e));
    }
  }

  function set(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    setParams(next, { replace: true });
  }

  return (
    <>
      <h1>Indicators</h1>
      <div className="filters">
        <input
          type="search"
          placeholder="Search value"
          aria-label="Search value"
          value={params.get("q") ?? ""}
          onChange={(e) => set("q", e.target.value)}
        />
        <select
          aria-label="Type"
          value={params.get("type") ?? ""}
          onChange={(e) => set("type", e.target.value)}
        >
          <option value="">All types</option>
          {TYPES.map((t) => (
            <option key={t} value={t}>
              {label(t)}
            </option>
          ))}
        </select>
        <select
          aria-label="Status"
          value={params.get("status") ?? ""}
          onChange={(e) => set("status", e.target.value)}
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <button onClick={() => void visitAll()}>Visit all unvisited websites</button>
      </div>
      {note && <p role="status">{note}</p>}
      {!list.data ? (
        <Loading error={list.error} />
      ) : (
        <>
          <Table head={["Value", "Type", "Complaints", "Status"]}>
            {list.data.items.map((i) => (
              <tr key={i.id}>
                <td className="value">
                  <Link to={`/indicators/${i.id}`}>{i.value}</Link>
                </td>
                <td>{label(i.type)}</td>
                <td>{i.complaints}</td>
                <td>
                  <Badge text={i.status} />
                </td>
              </tr>
            ))}
          </Table>
          <Pager
            page={page}
            total={list.data.total}
            size={list.data.page_size}
            onChange={(p) => set("page", String(p))}
          />
        </>
      )}
    </>
  );
}

type Detail = {
  type: string;
  value: string;
  status: string;
  lookalikes: { domain: string; reason: string }[];
  complaints: {
    id: number;
    complaint_id: string;
    date: string;
    method: string;
    context: string;
    found_in_text: boolean;
  }[];
};

export function Indicator() {
  const { id } = useParams();
  const { data: d, error } = useGet<Detail>(`/indicators/${id}`);
  if (!d) return <Loading error={error} />;
  return (
    <>
      {/* Suspect values are shown as text only, never as clickable links. */}
      <h1 className="value">{d.value}</h1>
      <p>
        {label(d.type)} <Badge text={d.status} />
      </p>
      {d.lookalikes.length > 0 && (
        <section className="card">
          <h2>Look-alike domains</h2>
          <ul>
            {d.lookalikes.map((l) => (
              <li key={l.domain}>
                <span className="value">{l.domain}</span> ({l.reason})
              </li>
            ))}
          </ul>
        </section>
      )}
      <h2>Complaints</h2>
      <Table head={["Complaint ID", "Date", "Found by", "Context"]}>
        {d.complaints.map((c) => (
          <tr key={c.id}>
            <td>
              <Link to={`/complaints/${c.id}`}>{c.complaint_id}</Link>
            </td>
            <td>{c.date}</td>
            <td>
              {c.method}
              {!c.found_in_text && <span className="badge danger">not in text, verify</span>}
            </td>
            <td>{c.context}</td>
          </tr>
        ))}
      </Table>
      {VISITABLE.includes(d.type) && (
        <WebsiteRecord key={id} id={id!} social={SOCIAL.includes(d.type)} />
      )}
    </>
  );
}
