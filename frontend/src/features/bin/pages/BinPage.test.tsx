import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { BinPage } from "./BinPage";
const mocks=vi.hoisted(()=>({list:vi.fn(),resources:vi.fn(),restore:vi.fn(),purge:vi.fn(),preview:vi.fn()}));
vi.mock("../api",()=>({listBin:mocks.list,listDeletableResources:mocks.resources,restoreRecord:mocks.restore,permanentlyDeleteRecord:mocks.purge,previewAccountErasure:mocks.preview}));
const entry={id:"batch",resource_key:"registered_customers",module_label:"Registered Customers",record_code:"AFS-CUS-347",record_summary:"Person A",document_id:"user",deleted_by:"owner",deleted_by_name:"Owner",deleted_at:"2026-12-14T00:00:00Z",purge_at:"2027-01-13T00:00:00Z",registered_mobile:"9876543210",linked_applications:2,retained_applications:1};
beforeEach(()=>{vi.clearAllMocks();mocks.list.mockResolvedValue({data:[entry],pagination:{total:1}});mocks.resources.mockResolvedValue([{key:"registered_customers",module_label:"Registered Customers"},{key:"applications",module_label:"Applications"}]);mocks.restore.mockResolvedValue({});mocks.purge.mockResolvedValue({purged:true,files_pending:0,identity_erased:true,mobile_released:true,erased_applications:2});mocks.preview.mockResolvedValue({name:"Person A",mobile:"9876543210",counts:{total:3},eligible_applications:2,protected_records:[],mobile_release_permitted:true});});
function mount(){return render(<MemoryRouter><BinPage/></MemoryRouter>);}
it("shows account metadata and requires typed confirmation inside the permanent-delete dialog",async()=>{
 mount();await screen.findByText("Person A");expect(screen.getByText("9876543210")).toBeVisible();expect(screen.getByText("Applications in batch: 2; retained: 1")).toBeVisible();
 fireEvent.click(screen.getByRole("button",{name:"Permanently Delete"}));const dialog=within(screen.getByRole("dialog"));
 expect(dialog.getByRole("button",{name:"Permanently Delete"})).toBeDisabled();
 fireEvent.change(dialog.getByLabelText("Type DELETE to permanently delete the registered account"),{target:{value:"DELETE"}});
 await waitFor(()=>expect(dialog.getByRole("button",{name:"Permanently Delete"})).toBeEnabled());fireEvent.click(dialog.getByRole("button",{name:"Permanently Delete"}));
 await waitFor(()=>expect(mocks.purge).toHaveBeenCalledWith("batch","DELETE"));
});
it("canceling restore or permanent deletion does not mutate records",async()=>{
 mount();await screen.findByText("Person A");fireEvent.click(screen.getByRole("button",{name:"Restore"}));fireEvent.click(within(screen.getByRole("dialog")).getByRole("button",{name:"Cancel"}));expect(mocks.restore).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole("button",{name:"Permanently Delete"}));fireEvent.click(within(screen.getByRole("dialog")).getByRole("button",{name:"Cancel"}));expect(mocks.purge).not.toHaveBeenCalled();
});
it("preserves the original confirmation and API call for individual application purge",async()=>{
 mocks.list.mockResolvedValue({data:[{...entry,id:"application",resource_key:"applications",module_label:"Applications"}],pagination:{total:1}});
 mount();await screen.findByText("Person A");fireEvent.click(screen.getByRole("button",{name:"Permanently Delete"}));const dialog=within(screen.getByRole("dialog"));expect(dialog.queryByLabelText("Type DELETE to permanently delete the registered account")).not.toBeInTheDocument();fireEvent.click(dialog.getByRole("button",{name:"Permanently Delete"}));await waitFor(()=>expect(mocks.purge).toHaveBeenCalledWith("application"));
});
it("renders retention failures within the confirmation dialog",async()=>{
 const {ApiError}=await import("@/shared/api/client");mocks.purge.mockRejectedValue(new ApiError("validation_error","KYC evidence requires retention review."));
 mount();await screen.findByText("Person A");fireEvent.click(screen.getByRole("button",{name:"Permanently Delete"}));const dialog=within(screen.getByRole("dialog"));fireEvent.change(dialog.getByLabelText("Type DELETE to permanently delete the registered account"),{target:{value:"DELETE"}});await waitFor(()=>expect(dialog.getByRole("button",{name:"Permanently Delete"})).toBeEnabled());fireEvent.click(dialog.getByRole("button",{name:"Permanently Delete"}));expect(await dialog.findByRole("alert")).toHaveTextContent("KYC evidence requires retention review.");
});

it("shows protected record IDs and blocks identity erasure when preview refuses mobile release",async()=>{
 mocks.preview.mockResolvedValue({name:"Person A",mobile:"9876543210",counts:{total:3},eligible_applications:2,protected_records:["loan_repayments/record-1: retention required"],mobile_release_permitted:false});mount();await screen.findByText("Person A");fireEvent.click(screen.getByRole("button",{name:"Permanently Delete"}));const dialog=within(screen.getByRole("dialog"));await dialog.findByText("loan_repayments/record-1: retention required");fireEvent.change(dialog.getByLabelText("Type DELETE to permanently delete the registered account"),{target:{value:"DELETE"}});expect(dialog.getByRole("button",{name:"Permanently Delete"})).toBeDisabled();expect(mocks.purge).not.toHaveBeenCalled();
});

it("does not report success when the server cannot confirm identity erasure and mobile release",async()=>{
 mocks.purge.mockResolvedValue({purged:true,files_pending:0,mobile_released:false,identity_erased:false});mount();await screen.findByText("Person A");fireEvent.click(screen.getByRole("button",{name:"Permanently Delete"}));const dialog=within(screen.getByRole("dialog"));fireEvent.change(dialog.getByLabelText("Type DELETE to permanently delete the registered account"),{target:{value:"DELETE"}});await waitFor(()=>expect(dialog.getByRole("button",{name:"Permanently Delete"})).toBeEnabled());fireEvent.click(dialog.getByRole("button",{name:"Permanently Delete"}));await dialog.findByRole("alert");expect(screen.queryByText(/Customer identity permanently deleted/)).not.toBeInTheDocument();expect(screen.getByRole("dialog")).toBeVisible();
});
