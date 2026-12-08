import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { KycDocumentReviewCard } from "./KycDocumentReviewCard";
import { reviewKycDocument } from "../kycApi";
import { ApiError } from "@/shared/api/client";
vi.mock("../kycApi", () => ({ reviewKycDocument: vi.fn() }));
const document = { id: "doc-1", field_key: "selfie", filename: "photo.png", review_status: "pending", content_type: "image/png", version: 1 };
beforeEach(() => { vi.mocked(reviewKycDocument).mockReset(); });
function setup() { const onUpdated = vi.fn().mockResolvedValue(undefined); render(<KycDocumentReviewCard document={document} label="Recent Photograph" submissionId="submission-1" editable disabled={false} onView={vi.fn()} onUpdated={onUpdated} />); return onUpdated; }
describe("individual KYC review", () => {
  it("shows a persisted green approval immediately and scopes the request to the submission", async () => {
    vi.mocked(reviewKycDocument).mockResolvedValue({ review_status: "approved", version: 2, review_reason: "", reviewed_at: "2026-12-08T09:00:00Z", reviewed_by: "owner" });
    const updated = setup(); await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Approved", { exact: true })).toHaveClass("text-green-800");
    expect(reviewKycDocument).toHaveBeenCalledWith("doc-1", 1, "approve", "", "submission-1"); expect(updated).toHaveBeenCalledOnce();
  });
  it.each(["Reject", "Reupload Required"])("requires an individual remark for %s", async label => {
    setup(); await userEvent.click(screen.getByRole("button", { name: label }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a specific remark"); expect(reviewKycDocument).not.toHaveBeenCalled();
  });
  it("sends the exact remark and retains the previous status on API failure", async () => {
    vi.mocked(reviewKycDocument).mockRejectedValue(new ApiError("conflict", "Another reviewer updated this document."));
    setup(); await userEvent.type(screen.getByLabelText("Reviewer remark for Recent Photograph"), "Photo is not clear. Please upload a new photograph.");
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Another reviewer"); expect(screen.getByText("Pending", { exact: true })).toBeVisible();
    await waitFor(() => expect(reviewKycDocument).toHaveBeenCalledWith("doc-1", 1, "reject", "Photo is not clear. Please upload a new photograph.", "submission-1"));
  });
});
