import { useState, type FormEvent } from "react";
import { api, message, type User } from "../api";

export function Login({ onLogin }: { onLogin: (s: { token: string; user: User }) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      onLogin(await api("/login", { method: "POST", json: Object.fromEntries(form) }));
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  }

  return (
    <form className="login card" onSubmit={submit}>
      <h1>Cyber Patrolling</h1>
      <label>
        Username
        <input name="username" autoComplete="username" required autoFocus />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        Log in
      </button>
    </form>
  );
}
