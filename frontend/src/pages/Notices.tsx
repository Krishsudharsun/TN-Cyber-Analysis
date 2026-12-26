import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, message } from "../api";
import { download } from "../download";
import { useGet } from "../hooks";
import { Loading, Table } from "../ui";

type Notice = {
  id: number;
  indicator_id: number;
  website: string;
  subject: string;
  body: string;
  created_by: string;
  updated_at: string;
  blocked: string;
};

export function Notices() {
  const list = useGet<Notice[]>("/notices");
  return (
    <>
      <h1>Notices</h1>
      {!list.data ? (
        <Loading error={list.error} />
      ) : list.data.length === 0 ? (
        <p className="muted">No drafts yet. Verify a website, then create a notice from it.</p>
      ) : (
        <Table head={["Draft", "Website", "By", "Updated (UTC)", "State"]}>
          {list.data.map((n) => (
            <tr key={n.id}>
              <td>
                <Link to={`/notices/${n.id}`}>Draft {n.id}</Link>
              </td>
              <td className="value">{n.website}</td>
              <td>{n.created_by}</td>
              <td>{n.updated_at.slice(0, 19).replace("T", " ")}</td>
              <td>{n.blocked || "Ready to download"}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  );
}

export function NoticeEditor() {
  const { id } = useParams();
  const data = useGet<Notice>(`/notices/${id}`);
  if (!data.data) return <Loading error={data.error} />;
  return <Editor key={data.data.id} notice={data.data} />;
}

function Editor({ notice }: { notice: Notice }) {
  const [subject, setSubject] = useState(notice.subject);
  const [body, setBody] = useState(notice.body);
  const [saved, setSaved] = useState({ subject: notice.subject, body: notice.body });
  const [note, setNote] = useState("");
  const changed = subject !== saved.subject || body !== saved.body;

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      await api(`/notices/${notice.id}`, { method: "PUT", json: { subject, body } });
      setSaved({ subject, body });
      setNote("Saved.");
    } catch (e) {
      setNote(message(e));
    }
  }

  async function get(format: "docx" | "pdf") {
    setNote("");
    try {
      await download(
        `/notices/${notice.id}/file?format=${format}`,
        `DRAFT-notice-${notice.id}.${format}`,
      );
    } catch (e) {
      setNote(message(e));
    }
  }

  return (
    <>
      <h1>
        Notice draft {notice.id} <span className="badge danger">DRAFT</span>
      </h1>
      <p>
        For <Link to={`/indicators/${notice.indicator_id}`}>{notice.website}</Link>
      </p>
      {notice.blocked && <p className="error">{notice.blocked}</p>}
      <form className="card" onSubmit={save}>
        <label>
          Subject
          <input value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} />
        </label>
        <label>
          Text
          <textarea rows={20} value={body} onChange={(e) => setBody(e.target.value)} />
        </label>
        <div className="filters">
          <button className="primary" disabled={!changed || !!notice.blocked}>
            Save
          </button>
          {(["docx", "pdf"] as const).map((format) => (
            <button
              type="button"
              key={format}
              disabled={changed || !!notice.blocked}
              onClick={() => void get(format)}
            >
              Download {format.toUpperCase()}
            </button>
          ))}
        </div>
        {changed && <p className="muted">Save before downloading.</p>}
        {note && <p role="status">{note}</p>}
      </form>
    </>
  );
}
