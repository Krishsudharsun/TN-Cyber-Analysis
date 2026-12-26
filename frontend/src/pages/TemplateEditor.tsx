import { useState, type FormEvent } from "react";
import { api, message } from "../api";
import { useGet } from "../hooks";
import { Loading } from "../ui";

export function TemplateEditor({ onSaved }: { onSaved: () => void }) {
  const data = useGet<{ subject: string; body: string }>("/notice-template");
  const [note, setNote] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const json = Object.fromEntries(new FormData(event.currentTarget));
    try {
      await api("/notice-template", { method: "PUT", json });
      setNote("Saved. New drafts use this wording.");
      onSaved();
    } catch (e) {
      setNote(message(e));
    }
  }

  if (!data.data) return <Loading error={data.error} />;
  return (
    <form onSubmit={save}>
      <p className="muted">
        Placeholders: {"{website} {website_type} {fraud_type} {complaint_ids} {evidence} {date}"}{" "}
        {"{officer}"}
      </p>
      <label>
        Subject
        <input name="subject" defaultValue={data.data.subject} required />
      </label>
      <label>
        Approved wording
        <textarea name="body" rows={14} defaultValue={data.data.body} required />
      </label>
      <button className="primary">Save template</button>
      {note && <p role="status">{note}</p>}
    </form>
  );
}
