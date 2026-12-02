import { useQuery } from "@tanstack/react-query";
import { getMyPermissions } from "@/features/access_control/api";
import { useAuth } from "@/features/auth/useAuth";

// Shared, cached read of the current user's own effective view/create/edit grants
// (`GET /my-permissions`) — mirrors `useNavKeys`'s pattern (one fetch, reused across
// every page that needs it, `staleTime` matched so both refresh together). This is a
// UI-support convenience for showing/hiding buttons — the backend independently
// enforces every action regardless of what this hook returns; hiding a button here
// never substitutes for the real `require_permission` check on the corresponding route.
//
// Owner is a hard short-circuit: `can()` always returns true for an Owner session
// without ever consulting the fetched grants (which are deliberately empty for Owner —
// see MyPermissionsResponse's own docstring) — Owner navigation/actions must never be
// gated by this hook, matching "Owner remains unrestricted."
export interface PermissionsApi {
  isOwner: boolean;
  loading: boolean;
  can: (moduleResource: string, action: string) => boolean;
  error?: string | null;
  retry?: () => void;
}

export function usePermissions(): PermissionsApi {
  const { role, userId } = useAuth();
  const isOwner = role === "owner";
  const { data, isLoading, isError, error, refetch } = useQuery({
    // Scope cached grants to the authenticated identity. A global key can reuse one
    // employee's permissions after another employee signs in until the cache is stale.
    queryKey: ["my-permissions", userId],
    queryFn: async ({ signal }) => {
      const controller = new AbortController();
      const cancel = () => controller.abort();
      signal.addEventListener("abort", cancel, { once: true });
      let timer: ReturnType<typeof setTimeout> | undefined;
      try {
        return await Promise.race([
          getMyPermissions(controller.signal),
          new Promise<never>((_, reject) => {
            timer = setTimeout(() => {
              reject(new Error("Loading permissions timed out. Please retry."));
              controller.abort();
            }, 15000);
          }),
        ]);
      } finally {
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
      }
    },
    retry: false,
    networkMode: "always",
    // Permission changes are security-sensitive. Keep the cache identity-scoped and
    // revalidate whenever a protected screen remounts; a re-login therefore never
    // continues on a stale grant snapshot.
    staleTime: 0,
    refetchOnMount: "always",
    enabled: !isOwner && !!userId, // Owner never needs this — see docstring above
  });

  const can = (moduleResource: string, action: string): boolean => {
    if (isOwner) return true;
    if (isError || !data) return false;
    if (moduleResource === "insurance_management:advisors" && data.catalog && ["view", "edit"].includes(action)) {
      // Mirror the existing Advisor dependencies' explicit OR grants, including
      // their pre-catalogue compatibility rule; do not infer access from other tabs.
      const agency = "insurance_management:recruitment.agency_code";
      const recruitment = data.catalog[agency] ? agency : "insurance_management:recruitment";
      return (data.grants[moduleResource] ?? []).includes(action)
        || (data.grants[recruitment] ?? []).includes(action)
        || (action === "view" && !data.catalog[moduleResource]
          && (data.grants["insurance_management:applications"] ?? []).includes("view"));
    }
    let key = moduleResource;
    // The API falls back to the parent only BEFORE a stage catalogue row exists.
    // A defined child with no effective grant is a denial, never a parent fallback.
    while (data.catalog && !data.catalog[key]?.includes(action) && key.includes(".")) {
      key = key.slice(0, key.lastIndexOf("."));
    }
    if ((data.grants[key] ?? []).includes(action)) return true;
    // The recruitment API retains its existing policy-lead entry grant only while
    // the requested stage has no applicable catalogue row.
    return !!data.catalog && key === "insurance_management:recruitment"
      && (data.grants["insurance_management:applications"] ?? []).includes(action);
  };

  return {
    isOwner, loading: !isOwner && !!userId && isLoading, can,
    error: !isOwner && isError ? (error instanceof Error ? error.message : "Unable to load permissions.") : null,
    retry: () => { void refetch(); },
  };
}
