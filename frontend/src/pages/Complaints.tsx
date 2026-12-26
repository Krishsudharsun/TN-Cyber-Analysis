import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, message, type Paged } from "../api";
import { useGet } from "../hooks";
import { Badge, label, Loading, Pager, Table } from "../ui";
import { ExportButtons } from "./Export";

type Row = {
  id: number;
  complaint_id: string;
  date: string;
  additional_info: string;
  indicators: number;
  ai_status: string;
};

type Detail = {
  complaint_id: string;
  date: string;
  additional_info: string;
  suspect_details: string;
  ai_status: string;
  ai_model: string;
  indicators: {
    id: number;
    type: string;
    value: string;
    method: string;
    found_in_text: boolean;
    complaints: number;
    status: string;
  }[];
};

export function Complaints() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const list = useGet<Paged<Row>>(`/complaints?page=${page}&q=${encodeURIComponent(q)}`);
  return (
    <>
      <h1>Complaints</h1>
      <ExportButtons />
      <input
        type="search"
        placeholder="Search ID or text"
        aria-label="Search complaints"
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setPage(1);
        }}
      />
      {!list.data ? (
        <Loading error={list.error} />
      ) : (
        <>
          <Table head={["Complaint ID", "Date", "Text", "Indicators", "AI"]}>
            {list.data.items.map((c) => (
              <tr key={c.id}>
                <td>
                  <Link to={`/complaints/${c.id}`}>{c.complaint_id}</Link>
                </td>
                <td>{c.date}</td>
                <td className="clip">{c.additional_info}</td>
                <td>{c.indicators}</td>
                <td>
                  <Badge text={c.ai_status} />
                </td>
              </tr>
            ))}
          </Table>
          <Pager page={page} total={list.data.total} size={list.data.page_size} onChange={setPage} />
        </>
      )}
    </>
  );
}

type Similar = { id: number; complaint_id: string; similarity: number; additional_info: string };

function SimilarComplaints({ id }: { id: string }) {
  const [found, setFound] = useState<Similar[]>();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  async function find() {
    setBusy(true);
    setNote("");
    try {
      setFound(await api<Similar[]>(`/complaints/${id}/similar`));
    } catch (e) {
      setNote(message(e));
    }
    setBusy(false);
  }

  return (
    <section className="card">
      <h2>Similar complaints</h2>
      <button disabled={busy} onClick={() => void find()}>
        {busy ? "Comparing…" : "Find similar (AI)"}
      </button>
      {note && <p className="error">{note}</p>}
      {found?.length === 0 && <p className="muted">None found.</p>}
      <ul>
        {found?.map((s) => (
          <li key={s.id}>
            <Link to={`/complaints/${s.id}`}>{s.complaint_id}</Link> (
            {Math.round(s.similarity * 100)}%): {s.additional_info}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Complaint() {
  const { id } = useParams();
  const { data: c, error } = useGet<Detail>(`/complaints/${id}`, 5000);
  if (!c) return <Loading error={error} />;
  return (
    <>
      <h1>Complaint {c.complaint_id}</h1>
      <section className="card">
        <p className="muted">
          {c.date} · AI <Badge text={c.ai_status} /> {c.ai_model}
        </p>
        <p className="text">{c.additional_info}</p>
        {c.suspect_details && <p className="text">{c.suspect_details}</p>}
      </section>
      <Table head={["Indicator", "Type", "Found by", "Complaints", "Status"]}>
        {c.indicators.map((i) => (
          <tr key={i.id}>
            <td className="value">
              <Link to={`/indicators/${i.id}`}>{i.value}</Link>
            </td>
            <td>{label(i.type)}</td>
            <td>
              {i.method}
              {!i.found_in_text && <span className="badge danger">not in text, verify</span>}
            </td>
            <td>{i.complaints}</td>
            <td>
              <Badge text={i.status} />
            </td>
          </tr>
        ))}
      </Table>
      <SimilarComplaints key={id} id={id!} />
    </>
  );
}
