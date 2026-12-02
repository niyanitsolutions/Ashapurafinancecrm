import type { ReactNode } from "react";
import { Button } from "@/components/buttons/Button";
import { usePermissions } from "../usePermissions";

// All staff pages share one finite, fail-closed permission load and retry state.
export function PermissionLoadBoundary({ children }: { children: ReactNode }) {
  const { loading, error, retry } = usePermissions();
  if (loading) return <p role="status" className="p-6">Loading permissions...</p>;
  if (error) return <div role="alert" className="p-6"><p>{error}</p><Button onClick={retry}>Retry permissions</Button></div>;
  return children;
}
