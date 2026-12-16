import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiRequest } from "@/shared/api/client";
import { CustomerFinancialVisibility } from "./CustomerFinancialVisibility";
import { PortalFinancialAmounts } from "./PortalFinancialAmounts";

vi.mock("@/shared/api/client",()=>({apiRequest:vi.fn()}));
beforeEach(()=>vi.resetAllMocks());

it("loads saved independent preferences and saves only flags and the observed version",async()=>{
  vi.mocked(apiRequest).mockResolvedValueOnce({version:7,show_approved_amount:true,show_disbursed_amount:false,approved_amount:200000,disbursed_amount:198000}).mockResolvedValueOnce({version:8,show_approved_amount:false,show_disbursed_amount:true});
  const saved=vi.fn();render(<CustomerFinancialVisibility applicationId="app" applicationVersion={7} onSaved={saved}/>);
  const approved=await screen.findByRole("checkbox",{name:"Show Approved Amount in Customer Portal"});
  const disbursed=screen.getByRole("checkbox",{name:"Show Disbursed Amount in Customer Portal"});
  expect(approved).toBeChecked();expect(disbursed).not.toBeChecked();
  fireEvent.click(approved);fireEvent.click(disbursed);fireEvent.click(screen.getByRole("button",{name:"Save visibility"}));
  await waitFor(()=>expect(saved).toHaveBeenCalledOnce());
  expect(JSON.parse(vi.mocked(apiRequest).mock.calls[1][1]?.body as string)).toEqual({version:7,show_approved_amount:false,show_disbursed_amount:true});
  expect(approved).not.toBeChecked();expect(disbursed).toBeChecked();
});

it.each([[true,true],[true,false],[false,true],[false,false]])("renders only returned financial values (%s/%s) while preserving the disbursement date",(approved,disbursed)=>{
 render(<PortalFinancialAmounts data={{...(approved?{approved_amount:200000}:{}),...(disbursed?{disbursed_amount:198000}:{}),disbursed_at:"2026-12-14T00:00:00Z"}}/>);
 expect(screen.queryByText("Approved Amount")!==null).toBe(approved);
 expect(screen.queryByText("Disbursed Amount")!==null).toBe(disbursed);
 expect(screen.getByText("Disbursement Date")).toBeVisible();
 expect(screen.queryByText(/₹0/)).not.toBeInTheDocument();
});
