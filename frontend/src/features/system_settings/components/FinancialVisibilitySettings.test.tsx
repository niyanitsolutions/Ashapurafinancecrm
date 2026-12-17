import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiRequest } from "@/shared/api/client";
import { OwnerFinancialVisibilitySettings } from "./FinancialVisibilitySettings";

vi.mock("@/shared/api/client",async importOriginal=>({...await importOriginal<typeof import("@/shared/api/client")>(),apiRequest:vi.fn()}));
const defaults={version:0,customer:{show_approved_amount:false,show_disbursed_amount:true,selected_enabled:false,selected_ids:[] as string[]},partner:{show_approved_amount:false,show_disbursed_amount:true,selected_enabled:false,selected_ids:[] as string[]}};
beforeEach(()=>vi.resetAllMocks());

it("loads defaults, searches and removes multiple identities, and saves independent policies explicitly",async()=>{
  vi.mocked(apiRequest).mockImplementation(async(path,options)=>{
    if(options?.method==="PUT")return {...JSON.parse(options.body as string),version:1};
    if(path.includes("/options"))return [{id:"customer-a",label:"Customer A",reference:"AFS-CUS-A",mobile:"9700040601"},{id:"customer-b",label:"Customer B",reference:"AFS-CUS-B",mobile:"9700041601"}];
    return structuredClone(defaults);
  });
  render(<OwnerFinancialVisibilitySettings/>);
  const customer=await screen.findByRole("region",{name:"Customer Portal Financial Visibility"});
  const partner=screen.getByRole("region",{name:"Partner Portal Financial Visibility"});
  expect(within(customer).getByLabelText("Show Disbursed Amount to all customers.")).toBeChecked();
  expect(within(customer).getByLabelText("Show Approved Amount to all customers.")).not.toBeChecked();
  fireEvent.click(within(customer).getByLabelText("Allow selected customers to see both Approved Amount and Disbursed Amount."));
  const search=within(customer).getByRole("combobox");fireEvent.focus(search);fireEvent.change(search,{target:{value:"Customer"}});
  fireEvent.click(await within(customer).findByRole("option",{name:/Customer A/}));
  fireEvent.click(within(customer).getByRole("option",{name:/Customer B/}));
  fireEvent.click(within(customer).getByRole("button",{name:"Remove Customer A"}));
  fireEvent.click(within(partner).getByLabelText("Show Approved Amount to all partners."));
  expect(vi.mocked(apiRequest).mock.calls.filter(([,options])=>options?.method==="PUT")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button",{name:"Save financial visibility"}));
  await screen.findByText("Financial visibility settings saved.");
  const call=vi.mocked(apiRequest).mock.calls.find(([,options])=>options?.method==="PUT")!;
  const payload=JSON.parse(call[1]!.body as string);
  expect(payload.customer.selected_ids).toEqual(["customer-b"]);expect(payload.customer.show_approved_amount).toBe(false);
  expect(payload.partner.show_approved_amount).toBe(true);expect(payload.partner.selected_ids).toEqual([]);
  fireEvent.click(within(customer).getByLabelText("Allow selected customers to see both Approved Amount and Disbursed Amount."));
  expect(within(customer).getByText(/Selections are saved/)).toBeVisible();
  expect(within(customer).getByRole("button",{name:"Remove Customer B"})).toBeVisible();
});

it("shows empty and search-error states without enabling a selection",async()=>{
  vi.mocked(apiRequest).mockImplementation(async path=>path.includes("/options")?[]:structuredClone(defaults));
  render(<OwnerFinancialVisibilitySettings/>);
  const toggle=await screen.findByLabelText("Allow selected customers to see both Approved Amount and Disbursed Amount.");
  fireEvent.click(toggle);fireEvent.focus(screen.getByRole("combobox"));
  await screen.findByText("No customers available.");
  vi.mocked(apiRequest).mockRejectedValue(new Error("Search unavailable"));
  fireEvent.change(screen.getByRole("combobox"),{target:{value:"missing"}});
  await screen.findByText("Something went wrong. Please try again.");
});

it("shows a failed save and retains unsaved settings",async()=>{
  vi.mocked(apiRequest).mockResolvedValueOnce(structuredClone(defaults)).mockRejectedValueOnce(new Error("Reload before saving"));
  render(<OwnerFinancialVisibilitySettings/>);
  const checkbox=await screen.findByLabelText("Show Approved Amount to all customers.");
  fireEvent.click(checkbox);fireEvent.click(screen.getByRole("button",{name:"Save financial visibility"}));
  await waitFor(()=>expect(screen.getByText("Something went wrong. Please try again.")).toBeVisible());
  expect(checkbox).toBeChecked();expect(screen.queryByText("Financial visibility settings saved.")).not.toBeInTheDocument();
});
