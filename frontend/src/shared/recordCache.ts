import { useEffect } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";

export const recordPagePolicy = {
  staleTime: 0,
  gcTime: 10 * 60_000,
  refetchOnMount: "always" as const,
  refetchOnWindowFocus: true,
  refetchOnReconnect: true,
  refetchInterval: 30_000,
  refetchIntervalInBackground: false,
};

const scheduled = new WeakMap<QueryClient, Promise<void>>();
export function invalidateRecordPages(client: QueryClient): Promise<void> {
  const pending = scheduled.get(client);
  if (pending) return pending;
  // A successful API write and its form callback may both invalidate. Coalesce
  // that turn, but allow a later write to cancel an older in-flight revalidation.
  const refresh = new Promise<void>((resolve, reject) => {
    setTimeout(() => {
      scheduled.delete(client);
      client.invalidateQueries({ predicate: query =>
        ["crm-records", "daily-operations", "daily-disbursement-summary", "application-disbursement"].includes(String(query.queryKey[0])),
      }).then(() => resolve(), reject);
    }, 0);
  });
  scheduled.set(client, refresh);
  return refresh;
}

// Install once under the existing QueryClientProvider. No row data crosses tabs.
export function useRecordCacheEvents() {
  const client = useQueryClient();
  useEffect(() => {
    const changed = () => { void invalidateRecordPages(client); };
    const session = () => { client.clear(); };
    window.addEventListener("afs-records-changed", changed);
    window.addEventListener("afs-work-transfer-changed", changed);
    window.addEventListener("afs-session-changed", session);
    return () => {
      window.removeEventListener("afs-records-changed", changed);
      window.removeEventListener("afs-work-transfer-changed", changed);
      window.removeEventListener("afs-session-changed", session);
    };
  }, [client]);
}
