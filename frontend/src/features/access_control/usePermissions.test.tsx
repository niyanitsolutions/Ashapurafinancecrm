import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePermissions } from "./usePermissions";

const auth = vi.hoisted(() => ({ role: "employee", userId: "employee-a" }));
const getMyPermissions = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => auth }));
vi.mock("@/features/access_control/api", () => ({ getMyPermissions }));

describe("usePermissions", () => {
  beforeEach(() => {
    auth.role = "employee";
    auth.userId = "employee-a";
    getMyPermissions.mockReset();
  });

  it("does not reuse one employee's cached grants for another employee", async () => {
    getMyPermissions
      .mockResolvedValueOnce({ grants: {} })
      .mockResolvedValueOnce({ grants: { "insurance_management:recruitment": ["view", "create"] } });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result, rerender } = renderHook(() => usePermissions(), { wrapper });

    await waitFor(() => expect(getMyPermissions).toHaveBeenCalledTimes(1));
    expect(result.current.can("insurance_management:recruitment", "create")).toBe(false);

    auth.userId = "employee-b";
    rerender();

    await waitFor(() => expect(getMyPermissions).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(result.current.can("insurance_management:recruitment", "create")).toBe(true));
  });

  it("loads the employee's grants after switching from an Owner session", async () => {
    auth.role = "owner";
    auth.userId = "owner-a";
    getMyPermissions.mockResolvedValue({
      grants: { "insurance_management:recruitment": ["view", "create", "edit"] },
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result, rerender } = renderHook(() => usePermissions(), { wrapper });

    expect(result.current.can("insurance_management:recruitment", "create")).toBe(true);
    expect(getMyPermissions).not.toHaveBeenCalled();

    auth.role = "employee";
    auth.userId = "employee-a";
    rerender();

    await waitFor(() => expect(getMyPermissions).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(result.current.can("insurance_management:recruitment", "edit")).toBe(true));
  });
});


it("uses the existing parent grant only when a stage catalogue row is absent", async () => {
 const client = new QueryClient({defaultOptions: {queries: {retry: false}}});
 getMyPermissions.mockResolvedValue({grants: {"loan_management:applications": ["view", "edit"]}, catalog: {"loan_management:applications":["view","edit"], "loan_management:applications.credit_evaluation":["view","edit"]}});
 const {result} = renderHook(() => usePermissions(), {wrapper: ({children}) => <QueryClientProvider client={client}>{children}</QueryClientProvider>});
 await waitFor(() => expect(result.current.can("loan_management:applications.new_customer", "view")).toBe(true));
 expect(result.current.can("loan_management:applications.credit_evaluation", "view")).toBe(false);
});

it("terminates failed permission loading and exposes a retryable error", async () => {
 const client = new QueryClient({defaultOptions: {queries: {retry: false}}});
 getMyPermissions.mockRejectedValue(new Error("Permission service unavailable"));
 const {result} = renderHook(() => usePermissions(), {wrapper: ({children}) => <QueryClientProvider client={client}>{children}</QueryClientProvider>});
 await waitFor(() => expect(result.current.loading).toBe(false));
 expect(result.current.error).toBe("Permission service unavailable");
 expect(result.current.can("leads:leads", "view")).toBe(false);
});

afterEach(() => vi.useRealTimers());
it("ends a stalled permission request after the deadline", async () => {
 vi.useFakeTimers(); auth.role="employee"; auth.userId="timeout-user";
 getMyPermissions.mockImplementation(() => new Promise(() => {}));
 const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
 const {result} = renderHook(() => usePermissions(), {wrapper:({children}) => <QueryClientProvider client={client}>{children}</QueryClientProvider>});
 expect(result.current.loading).toBe(true);
 await act(async () => {await vi.advanceTimersByTimeAsync(15001);});
 expect(result.current.loading).toBe(false);
 expect(result.current.error).toMatch(/timed out/);
 expect(result.current.can("leads:leads","view")).toBe(false);
 client.clear();
});

it("matches the Advisor API's existing agency-code grant without enabling a denied sibling", async () => {
 auth.role="employee";auth.userId="advisor-scope";
 getMyPermissions.mockResolvedValue({grants:{"insurance_management:recruitment.agency_code":["view","edit"]},catalog:{"insurance_management:advisors":["view","edit"],"insurance_management:recruitment.agency_code":["view","edit"],"insurance_management:recruitment.bop":["view","edit"]}});
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 const {result}=renderHook(()=>usePermissions(),{wrapper:({children})=><QueryClientProvider client={client}>{children}</QueryClientProvider>});
 await waitFor(()=>expect(result.current.can("insurance_management:advisors","edit")).toBe(true));
 expect(result.current.can("insurance_management:recruitment.bop","view")).toBe(false);
});
