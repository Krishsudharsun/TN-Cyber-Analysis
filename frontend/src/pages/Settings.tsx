import { useState, type FormEvent } from "react";
import { api, message, type User } from "../api";
import { useGet } from "../hooks";
import { label, Table } from "../ui";
import { TYPES } from "./Indicators";
import { RulesEditor } from "./RulesEditor";
import { TemplateEditor } from "./TemplateEditor";

type Entry = {
  id: number;
  list_name: string;
  type: string;
  value: string;
  source: string;
  category: string;
};
type Audit = { id: number; user: string; action: string; detail: string; time: string };

export function Settings() {
  const lists = useGet<Entry[]>("/lists");
  const users = useGet<User[]>("/users");
  const log = useGet<Audit[]>("/audit");
  const settings = useGet<{ lookups_enabled: boolean; monitor_hours: number }>("/settings");
  const [imported, setImported] = useState("");
  const [error, setError] = useState("");

  async function run(action: () => Promise<unknown>, done: () => void) {
    setError("");
    try {
      await action();
      done();
      log.reload();
    } catch (e) {
      setError(message(e));
    }
  }

  function add(path: string, reload: () => void) {
    return (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const form = event.currentTarget;
      const json = Object.fromEntries(new FormData(form));
      void run(
        () => api(path, { method: "POST", json }),
        () => {
          form.reset();
          reload();
        },
      );
    };
  }

  async function importCsv(input: HTMLInputElement) {
    const file = input.files?.[0];
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    setImported("");
    await run(
      async () => {
        const r = await api<{ added: number; skipped: number; failed: number }>("/lists/import", {
          method: "POST",
          body,
        });
        setImported(`Added ${r.added}, skipped ${r.skipped}, failed ${r.failed}.`);
      },
      lists.reload,
    );
    input.value = "";
  }

  return (
    <>
      <h1>Settings</h1>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <section className="card">
        <h2>Internet lookups</h2>
        <label className="check">
          <input
            type="checkbox"
            checked={settings.data?.lookups_enabled ?? false}
            disabled={!settings.data}
            onChange={(e) => {
              const json = { lookups_enabled: e.target.checked };
              void run(() => api("/settings", { method: "PUT", json }), settings.reload);
            }}
          />
          Allow domain lookups (only the domain name or IP address is sent out)
        </label>
        {settings.data && (
          <form
            className="filters"
            onSubmit={(event) => {
              event.preventDefault();
              const hours = Number(new FormData(event.currentTarget).get("hours"));
              const json = {
                lookups_enabled: settings.data!.lookups_enabled,
                monitor_hours: hours,
              };
              void run(() => api("/settings", { method: "PUT", json }), settings.reload);
            }}
          >
            <span>Recheck monitored sites every</span>
            <input
              className="narrow"
              name="hours"
              type="number"
              min={1}
              max={720}
              aria-label="Monitoring interval in hours"
              defaultValue={settings.data.monitor_hours}
              key={settings.data.monitor_hours}
            />
            <span>hours</span>
            <button>Save</button>
          </form>
        )}
      </section>

      <section className="card">
        <h2>Blacklist, whitelist and watch lists</h2>
        <form className="filters" onSubmit={add("/lists", lists.reload)}>
          <select name="list_name" aria-label="List">
            <option value="blacklist">Blacklist</option>
            <option value="whitelist">Whitelist</option>
            <option value="monitoring">Monitoring</option>
            <option value="actioned">Actioned</option>
          </select>
          <select name="type" aria-label="Type" defaultValue="domain">
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {label(t)}
              </option>
            ))}
          </select>
          <input name="value" placeholder="Value" aria-label="Value" required />
          <input name="source" placeholder="Source" aria-label="Source" defaultValue="Manual" />
          <input name="category" placeholder="Category" aria-label="Category" />
          <select name="reliability" aria-label="Reliability" defaultValue="reported">
            <option value="confirmed">Confirmed</option>
            <option value="reported">Reported</option>
            <option value="suspected">Suspected</option>
          </select>
          <button className="primary">Add</button>
        </form>
        <label>
          Import a blacklist CSV (columns: type, value, source, category, reliability)
          <input type="file" accept=".csv" onChange={(e) => void importCsv(e.target)} />
        </label>
        {imported && <p role="status">{imported}</p>}
        <Table head={["List", "Type", "Value", "Source", "Category", ""]}>
          {lists.data?.map((e) => (
            <tr key={e.id}>
              <td>{e.list_name}</td>
              <td>{label(e.type)}</td>
              <td className="value">{e.value}</td>
              <td>{e.source}</td>
              <td>{e.category}</td>
              <td>
                <button
                  onClick={() =>
                    void run(() => api(`/lists/${e.id}`, { method: "DELETE" }), lists.reload)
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
        <h2>Scoring rules and categories</h2>
        <RulesEditor onSaved={log.reload} />
      </section>

      <section className="card">
        <h2>Notice template</h2>
        <TemplateEditor onSaved={log.reload} />
      </section>

      <section className="card">
        <h2>Users</h2>
        <form className="filters" onSubmit={add("/users", users.reload)}>
          <input name="username" placeholder="Username" aria-label="Username" required />
          <input
            name="password"
            type="password"
            placeholder="Password (8+ characters)"
            aria-label="Password"
            autoComplete="new-password"
            required
          />
          <select name="role" aria-label="Role">
            <option value="analyst">Analyst</option>
            <option value="admin">Administrator</option>
          </select>
          <button className="primary">Add user</button>
        </form>
        <Table head={["Username", "Role", "Active", ""]}>
          {users.data?.map((u) => (
            <tr key={u.id}>
              <td>{u.username}</td>
              <td>{u.role}</td>
              <td>{u.active ? "Yes" : "No"}</td>
              <td>
                <button
                  onClick={() =>
                    void run(
                      () => api(`/users/${u.id}`, { method: "PATCH", json: { active: !u.active } }),
                      users.reload,
                    )
                  }
                >
                  {u.active ? "Disable" : "Enable"}
                </button>
              </td>
            </tr>
          ))}
        </Table>
      </section>

      <section className="card">
        <h2>Audit log (latest 200)</h2>
        <Table head={["Time (UTC)", "User", "Action", "Detail"]}>
          {log.data?.map((a) => (
            <tr key={a.id}>
              <td>{a.time.slice(0, 19).replace("T", " ")}</td>
              <td>{a.user}</td>
              <td>{a.action}</td>
              <td>{a.detail}</td>
            </tr>
          ))}
        </Table>
      </section>
    </>
  );
}
