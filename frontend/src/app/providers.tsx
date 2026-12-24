import { useRecordCacheEvents } from "@/shared/recordCache";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { AuthProvider } from "@/features/auth/context";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
    },
  },
});

function RecordCacheEvents() { useRecordCacheEvents(); return null; }

export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider><RecordCacheEvents />{children}</AuthProvider>
    </QueryClientProvider>
  );
}
