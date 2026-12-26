import { loadSession } from "./api";

/** Downloads need the login token, so the file is fetched first and then saved. */
export async function download(path: string, filename: string) {
  const response = await fetch(`/api${path}`, {
    headers: { Authorization: `Bearer ${loadSession()?.token}` },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `Download failed (${response.status})`);
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
