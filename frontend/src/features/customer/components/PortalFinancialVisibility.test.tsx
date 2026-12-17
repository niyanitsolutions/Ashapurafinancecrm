import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiRequest } from "@/shared/api/client";
import { PortalFinancialVisibility } from "./PortalFinancialVisibility";
import { PortalFinancialAmounts } from "./PortalFinancialAmounts";

vi.mock("@/shared/api/client",()=>({apiRequest:vi.fn()}));
afterEach(()=>{vi.useRealTimers();vi.resetAllMocks();});
it("revokes amounts on an already-open screen, preserves dates, and fails closed on revalidation errors",async()=>{
  vi.useFakeTimers();
  vi.mocked(apiRequest).mockResolvedValueOnce({show_approved_amount:true,show_disbursed_amount:true}).mockResolvedValueOnce({show_approved_amount:false,show_disbursed_amount:true}).mockRejectedValue(new Error("Offline"));
  render(<PortalFinancialVisibility><PortalFinancialAmounts data={{approved_amount:210000,disbursed_amount:198000,disbursed_at:"2026-12-16T00:00:00Z"}}/></PortalFinancialVisibility>);
  await act(async()=>{});expect(screen.getByText("Approved Amount")).toBeVisible();
  await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});
  expect(screen.queryByText("Approved Amount")).not.toBeInTheDocument();expect(screen.getByText("Disbursed Amount")).toBeVisible();
  await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});
  expect(screen.queryByText("Disbursed Amount")).not.toBeInTheDocument();expect(screen.getByText("Disbursement Date")).toBeVisible();
});
