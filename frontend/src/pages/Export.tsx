import { useState } from "react";
import { message } from "../api";
import { download } from "../download";

export function ExportButtons() {
  const [note, setNote] = useState("");

  async function get(format: "csv" | "xlsx") {
    setNote("");
    try {
      await download(`/export?format=${format}`, `cyber-patrol-records.${format}`);
    } catch (e) {
      setNote(message(e));
    }
  }

  return (
    <div className="filters">
      <button onClick={() => void get("csv")}>Export CSV</button>
      <button onClick={() => void get("xlsx")}>Export XLSX</button>
      {note && <span className="error">{note}</span>}
    </div>
  );
}
