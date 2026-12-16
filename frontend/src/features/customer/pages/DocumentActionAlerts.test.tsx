import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { DocumentActionAlerts } from "./PortalHomePage";
import type { PortalDashboard, DocumentPreviewItem } from "@/features/customer/api";

const doc = (id:string, uploaded=false, verification_status: DocumentPreviewItem["verification_status"]=null): DocumentPreviewItem => ({document_type_id:id,document_type_name:id,note:null,uploaded,verification_status});
function show(documents:DocumentPreviewItem[]) {
  return render(<MemoryRouter><DocumentActionAlerts dashboard={{application_id:"app-1",document_groups:[{section:null,documents}]} as PortalDashboard}/></MemoryRouter>);
}
describe("document action alerts",()=>{
  it("shows independent counts, excludes verified and submitted documents, and deduplicates requirements",()=>{
    show([doc("pending"),doc("pending"),doc("rejected",true,"rejected"),doc("verified",true,"verified"),doc("awaiting-review",true,"pending")]);
    expect(screen.getByText(/1 document pending/)).toBeInTheDocument();
    expect(screen.getByText(/1 document rejected/)).toBeInTheDocument();
    expect(screen.getByRole("link",{name:"Upload Pending Documents"})).toHaveAttribute("href","/portal/documents?application=app-1&status=pending");
    expect(screen.getByRole("link",{name:"Re-upload Rejected Documents"})).toHaveAttribute("href","/portal/documents?application=app-1&status=rejected");
  });
  it("removes actions when upload and verification statuses change",()=>{
    const view=show([doc("a"),doc("b",true,"rejected")]);
    view.rerender(<MemoryRouter><DocumentActionAlerts dashboard={{application_id:"app-1",document_groups:[{section:null,documents:[doc("a",true,"pending"),doc("b",true,"verified")]}]} as PortalDashboard}/></MemoryRouter>);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
  it("does not request an unavailable document",()=>{show([{...doc("a"),document_status:"not_available"}]);expect(screen.queryByRole("link")).not.toBeInTheDocument();});
  it("does not make optional missing or rejected documents mandatory",()=>{show([{...doc("optional"),required:false},{...doc("optional-rejected",true,"rejected"),required:false}]);expect(screen.queryByRole("link")).not.toBeInTheDocument();});
});
