import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProductSelectionPage } from "./ProductSelectionPage";
import type { NamedMasterData } from "@/features/system_settings/api";
import { webcrypto } from "node:crypto";
import { ApiError } from "@/shared/api/client";

vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ userId: "synthetic-customer" }) }));

const startApplication = vi.fn();
const listPortalProducts = vi.fn();
const listPortalInsuranceCategories = vi.fn();
const listOwnApplications = vi.fn(() => Promise.resolve([]));

vi.mock("@/features/customer/api", async () => {
  const actual = await vi.importActual<typeof import("@/features/customer/api")>("@/features/customer/api");
  return {
    ...actual,
    startApplication: (...a: unknown[]) => startApplication(...a),
    listPortalProducts: (...a: unknown[]) => listPortalProducts(...(a as [])),
    listPortalInsuranceCategories: (...a: unknown[]) => listPortalInsuranceCategories(...(a as [])),
    listOwnApplications: () => listOwnApplications(),
  };
});

const cat = (id: string, name: string): NamedMasterData => ({
  id,
  name,
  description: null,
  status: "active",
  created_at: "",
  updated_at: "",
});

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/portal/applications/new" element={<ProductSelectionPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ProductSelectionPage", () => {
  beforeEach(() => {
    vi.stubGlobal("crypto", webcrypto);
    sessionStorage.clear();
    startApplication.mockReset();
    listPortalProducts.mockReset();
    listPortalInsuranceCategories.mockReset();
    listOwnApplications.mockReset().mockResolvedValue([]);
  });

  it("insurance is a two-step flow: category first, then category-scoped products", async () => {
    listPortalInsuranceCategories.mockResolvedValue([cat("c1", "Health Insurance"), cat("c2", "Life Insurance")]);
    listPortalProducts.mockResolvedValue([cat("p1", "Family Health Plus")]);
    const user = userEvent.setup();
    renderAt("/portal/applications/new?category=insurance");

    await screen.findByText("Choose an insurance category");
    expect(screen.getByText("Health Insurance")).toBeInTheDocument();
    expect(listPortalProducts).not.toHaveBeenCalled();

    await user.click(screen.getByText("Health Insurance"));
    await waitFor(() =>
      expect(listPortalProducts).toHaveBeenCalledWith("insurance", { insuranceCategoryId: "c1" }),
    );
    await screen.findByText("Family Health Plus");
  });

  it("loan stays a one-step flat product list", async () => {
    listPortalProducts.mockResolvedValue([cat("lp1", "Personal Loan")]);
    renderAt("/portal/applications/new?category=loan");

    await screen.findByText("Personal Loan");
    expect(listPortalProducts).toHaveBeenCalledWith("loan");
    expect(listPortalInsuranceCategories).not.toHaveBeenCalled();
    expect(screen.queryByText("Choose an insurance category")).not.toBeInTheDocument();
  });
});

it("offers an intentional new same-product application and preserves its retry key", async () => {
  vi.stubGlobal("crypto", webcrypto);
  sessionStorage.clear();
  startApplication.mockReset().mockRejectedValue(new ApiError("network_error", "Network response lost"));
  listPortalProducts.mockResolvedValue([cat("loan", "Personal Loan")]);
  listOwnApplications.mockResolvedValue([{ id: "prior", product_category: "loan", product_id: "loan", status: "draft" }] as never);
  const view = renderAt("/portal/applications/new");
  fireEvent.click(await screen.findByRole("button", { name: "Start another Personal Loan application" }));
  await screen.findByText("Unable to connect to the server. Please check your internet connection.");
  const key = startApplication.mock.calls[0][2];
  expect(startApplication).toHaveBeenCalledWith("loan", "loan", key, true);
  view.unmount();
  renderAt("/portal/applications/new");
  fireEvent.click(await screen.findByRole("button", { name: "Start another Personal Loan application" }));
  await waitFor(() => expect(startApplication).toHaveBeenCalledTimes(2));
  expect(startApplication.mock.calls[1]).toEqual(["loan", "loan", key, true]);
});

it("orders the ten existing loans and highlights the credit card subtitle", async () => {
  const names = ["Personal Loan", "Business Loan", "Property Loan", "Home Loan", "Used Bike Loan", "Used Car Loan", "New Car Loan", "Machinery Loan", "FD Based Credit Card", "Education Loan"];
  listPortalProducts.mockResolvedValue([...names].reverse().map((name) => cat(name, name)));
  listOwnApplications.mockResolvedValue([]);
  renderAt("/portal/applications/new?category=loan");
  await screen.findByText("Education Loan");
  const buttons = screen.getAllByRole("button");
  expect(buttons).toHaveLength(10);
  names.forEach((name, index) => expect(buttons[index]).toHaveTextContent(name));
  expect(screen.getByText("For CIBIL Score Improvement")).toBeVisible();
  expect(screen.getByText("Personal Loan")).toHaveClass("font-bold");
});

it("resolves a cached draft through the backend instead of trusting a stale application URL", async () => {
  listPortalProducts.mockResolvedValue([cat("loan", "Personal Loan")]);
  listOwnApplications.mockResolvedValue([{ id: "stale", product_category: "loan", product_id: "loan", status: "draft" }] as never);
  startApplication.mockRejectedValue(new Error("Controlled backend error"));
  renderAt("/portal/applications/new");
  fireEvent.click(await screen.findByText("Personal Loan"));
  await waitFor(() => expect(startApplication).toHaveBeenCalledWith("loan", "loan", expect.any(String)));
  expect(await screen.findByRole("alert")).toBeVisible();
});

it("can start a product while the optional application-history request is still pending", async () => {
  listPortalProducts.mockResolvedValue([cat("loan", "Personal Loan")]);
  listOwnApplications.mockReturnValue(new Promise(() => {}));
  startApplication.mockRejectedValue(new Error("Controlled backend error"));
  renderAt("/portal/applications/new");
  const product = await screen.findByRole("button", { name: /Personal Loan/ });
  expect(product).toBeEnabled();
  fireEvent.click(product);
  await waitFor(() => expect(startApplication).toHaveBeenCalledWith("loan", "loan", expect.any(String)));
});
