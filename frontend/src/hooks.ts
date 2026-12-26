import { useCallback, useEffect, useState } from "react";
import { api, message } from "./api";

/** Load a GET endpoint; optionally refresh it on a timer. */
export function useGet<T>(path: string, refreshMs = 0) {
  const [state, setState] = useState<{ path: string; data?: T; error?: string }>({ path });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let live = true;
    const run = () =>
      api<T>(path).then(
        (data) => live && setState({ path, data }),
        (error) => live && setState({ path, error: message(error) }),
      );
    void run();
    const timer = refreshMs ? window.setInterval(run, refreshMs) : undefined;
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [path, refreshMs, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const current = state.path === path ? state : undefined; // never show another page's data
  return { data: current?.data, error: current?.error, reload };
}
