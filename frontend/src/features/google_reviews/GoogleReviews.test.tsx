import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { NAV_SECTIONS } from "@/components/layout/navConfig";
import { CommonQR, RegistrationQRButton, RegistrationQRLanding } from "@/features/public_qr/CommonQR";
import { GoogleReviewsPage } from "./GoogleReviewsPage";
import { PublicReviewPage } from "./PublicReviewPage";

const mocks = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn(), role: "owner", bootstrapping: false, can: vi.fn() }));
vi.mock("@/shared/api/client", () => ({ apiRequest: mocks.request, apiBlob: mocks.blob }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ role: mocks.role, userId: "test-owner", isBootstrapping: mocks.bootstrapping }) }));
vi.mock("@/features/access_control/usePermissions", () => ({ usePermissions: () => ({ can: mocks.can }) }));
const google = "https://search.google.com/local/writereview?placeid=ChIJkZAbnW9trjsR0TuzT-aQ";
const qr = { public_id: "fixed-identity", url: "https://example.test/review/fixed-identity", active: true, purpose: "reviews" };
const settings = { business_name: "Ashapura Financial Services", brand_colour: "#ff7900", welcome_heading: "Tell us about your experience", welcome_description: "Honest feedback welcome", thank_you: "Thanks for your honest feedback", google_review_url: google, business_profile_name: "Ashapura", enabled: true, use_company_logo: false, show_name: true, show_phone: false, questions: [], privacy_notice: "Feedback stays in CRM", consent_required: true };
const publicData = { ...settings, visit_token: "visit", suggestions: [{ prompt: "What could we improve?", language: "en", category: "general" }], logo_url: null };
function mount(node: React.ReactNode, path = "/google-reviews") {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><MemoryRouter initialEntries={[path]}>{node}</MemoryRouter></QueryClientProvider>);
}
beforeEach(() => {
  vi.clearAllMocks(); mocks.role = "owner"; mocks.bootstrapping = false; mocks.can.mockReturnValue(true);
  vi.stubGlobal("open", vi.fn()); URL.createObjectURL = vi.fn(() => "blob:preview"); URL.revokeObjectURL = vi.fn();
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  mocks.blob.mockResolvedValue(new Blob(["dummy"]));
  mocks.request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.startsWith("/public/reviews/") && !init?.method) return publicData;
    if (path.startsWith("/public/reviews/")) return { submitted: true, thank_you: settings.thank_you, google_review_url: google };
    if (path.includes("/overview")) return { total: 5, average: 3, distribution: { 1: 1, 2: 1, 3: 1, 4: 1, 5: 1 }, scans: 8, google_clicks: 2, trends: [{ id: "2026-12-21", count: 5 }], recent: [] };
    if (path.includes("/feedback")) return { items: [], total: 0 };
    if (path.endsWith("/settings")) return settings;
    if (path.startsWith("/common-qr")) return init?.method === "PATCH" ? { ...qr, active: false } : qr;
    if (path.startsWith("/public/registration-qr")) return { entry_token: "validated-entry" };
    return [];
  });
});

it("adds a real permission-backed sidebar entry", () => {
  expect(NAV_SECTIONS.flatMap(s => s.items).find(i => i.matchKey === "google_reviews")).toMatchObject({ label: "Google Reviews", to: "/google-reviews" });
});

it.each([1, 2, 3, 4, 5])("saves %i-star feedback with the requested rating-specific flow", async rating => {
  mount(<Routes><Route path="/review/:identity" element={<PublicReviewPage />} /></Routes>, "/review/fixed");
  await screen.findByText("Tell us about your experience");
  expect(screen.queryByRole("button", { name: /Google|Copy Review/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: `${rating} star${rating === 1 ? "" : "s"}` }));
  expect(screen.getByRole("button", { name: rating >= 4 ? "Copy Review & Continue" : "Submit feedback" })).toBeVisible();
  fireEvent.click(screen.getByText("Ideas to help describe your experience"));
  fireEvent.click(screen.getByRole("button", { name: /What could we improve/ }));
  fireEvent.change(screen.getByLabelText("Your genuine feedback (optional)"), { target: { value: "My independently edited honest feedback" } });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: rating >= 4 ? "Copy Review & Continue" : "Submit feedback" }));
  await screen.findByRole("dialog");
  expect(screen.getByText("Your feedback has been received.", { exact: true })).toBeVisible();
  const call = mocks.request.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(call![1].body)).toMatchObject({ rating, comment: "My independently edited honest feedback", consent: true });
  expect(screen.getByRole("dialog").parentElement).toHaveClass("items-center");
  if (rating >= 4) {
    expect(screen.getByRole("button", { name: "Copy Review & Continue" })).toBeVisible();
    expect(window.open).toHaveBeenCalledTimes(1);
  } else {
    expect(screen.queryByRole("button", { name: "Copy Review & Continue" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "open Google reviews" })).not.toBeInTheDocument();
    expect(window.open).not.toHaveBeenCalled();
  }
});

it("renders overview metrics, feedback filters and exports", async () => {
  mount(<GoogleReviewsPage />);
  await screen.findByText("Average CRM rating / 5");
  expect(screen.getByText("Google link clicks")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Feedback" }));
  fireEvent.change(screen.getByLabelText("Search feedback"), { target: { value: "partial" } });
  fireEvent.change(screen.getByLabelText("Rating"), { target: { value: "2" } });
  await waitFor(() => expect(mocks.request.mock.calls.some(([p]) => p.includes("search=partial") && p.includes("rating=2"))).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
  await waitFor(() => expect(mocks.blob).toHaveBeenCalledWith(expect.stringContaining("/google-reviews/export?")));
});

it("shows permanent QR preview, downloads and Owner lifecycle controls", async () => {
  mount(<CommonQR purpose="reviews" />);
  await screen.findByAltText("Permanent reviews QR artwork");
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
  await waitFor(() => expect(mocks.blob).toHaveBeenCalledWith("/common-qr/reviews/artwork?format=pdf"));
  fireEvent.click(screen.getByRole("button", { name: "Disable" }));
  await screen.findByText("Disabled – new scans are unavailable");
  expect(screen.getByRole("button", { name: "Reactivate" })).toBeVisible();
});

it("hides Owner controls from Employees and registration generation without grants", async () => {
  mocks.role = "employee"; mocks.can.mockReturnValue(false);
  mount(<><GoogleReviewsPage /><RegistrationQRButton /></>);
  await screen.findByText("Average CRM rating / 5");
  expect(screen.queryByRole("button", { name: "Settings" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "QR Generate" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Export CSV" })).not.toBeInTheDocument();
});

it("saves Owner settings through the real API boundary", async () => {
  mount(<GoogleReviewsPage />);
  fireEvent.click(screen.getByRole("button", { name: "Settings" }));
  await screen.findByLabelText("Business name");
  fireEvent.change(screen.getByLabelText("Google review URL"), { target: { value: google } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() => expect(mocks.request).toHaveBeenCalledWith("/google-reviews/settings", expect.objectContaining({ method: "PUT" })));
});

it("opens registration through existing login with a validated server entry", async () => {
  mount(<Routes><Route path="/register-qr/:identity" element={<RegistrationQRLanding />} /><Route path="/login" element={<p>Existing customer login</p>} /></Routes>, "/register-qr/fixed");
  await screen.findByText("Existing customer login");
  expect(sessionStorage.getItem("afs_registration_qr_entry")).toBe("validated-entry");
});

it("waits for existing authentication before choosing the registration destination", async () => {
  mocks.bootstrapping = true;
  const content = <MemoryRouter initialEntries={["/register-qr/fixed"]}><Routes><Route path="/register-qr/:identity" element={<RegistrationQRLanding />} /><Route path="/portal/applications/new" element={<p>Existing product selection</p>} /></Routes></MemoryRouter>;
  const view = render(content);
  expect(mocks.request).not.toHaveBeenCalled();
  mocks.bootstrapping = false; mocks.role = "customer";
  view.rerender(<MemoryRouter initialEntries={["/register-qr/fixed"]}><Routes><Route path="/register-qr/:identity" element={<RegistrationQRLanding />} /><Route path="/portal/applications/new" element={<p>Existing product selection</p>} /></Routes></MemoryRouter>);
  await screen.findByText("Existing product selection");
});

it("shows a safe unavailable state for a disabled public QR", async () => {
  mocks.request.mockRejectedValue(new Error("This QR entry is unavailable."));
  mount(<Routes><Route path="/review/:identity" element={<PublicReviewPage />} /></Routes>, "/review/disabled");
  expect(await screen.findByRole("alert")).toHaveTextContent("This QR entry is unavailable.");
  expect(screen.queryByRole("button", { name: "Submit feedback" })).not.toBeInTheDocument();
});

it("previews a suggestion file and imports only the valid rows", async () => {
  const original = mocks.request.getMockImplementation()!;
  mocks.request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.endsWith("suggestions/preview")) return { rows: [{ prompt: "How was your visit?", language: "en", category: "service", active: true }], total: 3, duplicate_rows: [3], errors: [{ row: 4, message: "Invalid prompt" }] };
    if (path.endsWith("suggestions/import")) return { created: 1, duplicates: 0 };
    return original(path, init);
  });
  mount(<GoogleReviewsPage />);
  fireEvent.click(screen.getByRole("button", { name: "Comment Suggestions" }));
  fireEvent.change(screen.getByLabelText(/Preview CSV/), { target: { files: [new File(["prompt\nHow was your visit?"], "prompts.csv", { type: "text/csv" })] } });
  await screen.findByText("3 rows · 1 valid · 1 duplicates · 1 errors");
  expect(screen.getByText("Row 4: Invalid prompt")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Import valid rows" }));
  await screen.findByText("Imported 1; skipped 0 duplicates.");
  expect(JSON.parse(mocks.request.mock.calls.find(([p]) => p.endsWith("suggestions/import"))![1].body).rows).toHaveLength(1);
});

it("creates a real campaign instead of generating customer-specific QR identities", async () => {
  mount(<GoogleReviewsPage />);
  fireEvent.click(screen.getByRole("button", { name: "Campaigns" }));
  fireEvent.change(screen.getByLabelText("Campaign name"), { target: { value: "Service feedback" } });
  fireEvent.click(screen.getByRole("button", { name: "Create campaign" }));
  await waitFor(() => expect(mocks.request).toHaveBeenCalledWith("/google-reviews/campaigns", expect.objectContaining({ method: "POST" })));
  expect(mocks.request.mock.calls.some(([p]) => p.startsWith("/common-qr"))).toBe(false);
});

it("renders customer HTML as text and keeps staff follow-up separate from the original comment", async () => {
  const original = mocks.request.getMockImplementation()!;
  const row = { id: "feedback", rating: 1, name: "Customer", phone: "", comment: '<img src="bad" onerror="alert(1)">', created_at: "2026-12-21T10:00:00Z", follow_up_required: false, assignee_id: null, follow_up_status: "not_started", answers: [], consent: true, privacy_notice: "Original notice" };
  mocks.request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("/feedback") && init?.method === "PATCH") return { ...row, notes: [{ text: "Staff follow-up note", actor_id: "owner", created_at: row.created_at }] };
    if (path.includes("/feedback")) return { items: [row], total: 1 };
    return original(path, init);
  });
  mount(<GoogleReviewsPage />);
  fireEvent.click(screen.getByRole("button", { name: "Feedback" }));
  await screen.findByText(row.comment);
  expect(document.querySelector('img[src="bad"]')).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "View feedback" }));
  await screen.findByRole("dialog");
  fireEvent.change(screen.getByLabelText("New internal note"), { target: { value: "Staff follow-up note" } });
  fireEvent.click(screen.getByRole("button", { name: "Save follow-up" }));
  await screen.findByText("Staff follow-up note");
  const call = mocks.request.mock.calls.find(([path, init]) => path.includes("/feedback/") && init?.method === "PATCH")!;
  const body = JSON.parse(call[1].body);
  expect(body.note).toBe("Staff follow-up note");
  expect(body).not.toHaveProperty("comment");
  expect(document.querySelector('img[src="bad"]')).toBeNull();
});

async function saveComment(comment = "  Exact review\nUnicode \u{1F44D} caf\u00e9  ") {
  mount(<Routes><Route path="/review/:identity" element={<PublicReviewPage />} /></Routes>, "/review/fixed");
  await screen.findByText("Tell us about your experience");
  fireEvent.click(screen.getByRole("radio", { name: "5 stars" }));
  fireEvent.change(screen.getByLabelText("Your genuine feedback (optional)"), { target: { value: comment } });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Copy Review & Continue" }));
  await screen.findByRole("dialog");
  return comment;
}

it.each(["success", "denied", "unavailable"])("copies exact saved text with %s clipboard access independently of blocked navigation", async mode => {
  const copy = vi.fn().mockImplementation(() => mode === "denied" ? Promise.reject(new Error("Denied")) : Promise.resolve());
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: mode === "unavailable" ? undefined : { writeText: copy } });
  const comment = await saveComment();
  fireEvent.click(screen.getByRole("button", { name: "Copy Review & Continue" }));
  if (mode === "success") await screen.findByText(/Review copied/);
  else expect(await screen.findByLabelText(/select and copy/)).toHaveValue(comment);
  if (mode !== "unavailable") expect(copy).toHaveBeenCalledWith(comment);
  expect(screen.getByRole("link", { name: "open Google reviews" })).toHaveAttribute("href", google);
  expect(mocks.request.mock.calls.filter(([path, init]) => init?.method === "POST" && !path.endsWith("google-click"))).toHaveLength(1);
});

it.each([400, 401, 403, 500, "offline", "timeout"])("retains feedback and retry key after %s without false success", async failure => {
  const original = mocks.request.getMockImplementation()!;
  mocks.request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") throw new Error(String(failure));
    return original(path, init);
  });
  mount(<Routes><Route path="/review/:identity" element={<PublicReviewPage />} /></Routes>, "/review/fixed");
  await screen.findByText("Tell us about your experience");
  fireEvent.click(screen.getByRole("radio", { name: "3 stars" }));
  fireEvent.change(screen.getByLabelText("Your genuine feedback (optional)"), { target: { value: "Keep my feedback" } });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
  await screen.findByRole("alert");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByLabelText("Your genuine feedback (optional)")).toHaveValue("Keep my feedback");
  fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
  await waitFor(() => expect(mocks.request.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(2));
  const calls = mocks.request.mock.calls.filter(([, init]) => init?.method === "POST");
  expect(JSON.parse(calls[0][1].body).request_key).toBe(JSON.parse(calls[1][1].body).request_key);
});

it("does not duplicate a slow submission and opens the verified destination independently of clipboard denial", async () => {
  let resolve!: (value: unknown) => void;
  const original = mocks.request.getMockImplementation()!;
  mocks.request.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(done => { resolve = done; }) : original(path, init));
  mount(<Routes><Route path="/review/:identity" element={<PublicReviewPage />} /></Routes>, "/review/fixed");
  await screen.findByText("Tell us about your experience");
  fireEvent.click(screen.getByRole("radio", { name: "5 stars" }));
  fireEvent.change(screen.getByLabelText("Your genuine feedback (optional)"), { target: { value: "Submitted snapshot" } });
  fireEvent.click(screen.getByRole("checkbox"));
  const button = screen.getByRole("button", { name: "Copy Review & Continue" });
  fireEvent.click(button); fireEvent.click(button);
  expect(button).toBeDisabled();
  expect(mocks.request.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  fireEvent.change(screen.getByLabelText("Your genuine feedback (optional)"), { target: { value: "Later edit during network wait" } });
  resolve({ submitted: true });
  await screen.findByRole("dialog");
  const replace = vi.fn();
  vi.stubGlobal("open", vi.fn(() => ({ opener: {}, location: { replace } })));
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) } });
  fireEvent.click(screen.getByRole("button", { name: "Copy Review & Continue" }));
  expect(replace).toHaveBeenCalledWith(google);
  await screen.findByText(/Automatic copy was unavailable/);
  expect(screen.getByLabelText(/select and copy/)).toHaveValue("Submitted snapshot");
});

it.each(["missing", "throws"])("keeps received feedback after %s Google navigation", async mode => {
  const original = mocks.request.getMockImplementation()!;
  if (mode === "missing") mocks.request.mockImplementation((path: string, init?: RequestInit) => !init?.method && path.startsWith("/public/reviews/") ? Promise.resolve({ ...publicData, google_review_url: "" }) : original(path, init));
  else vi.stubGlobal("open", vi.fn(() => { throw new Error("navigation failed"); }));
  await saveComment();
  fireEvent.click(screen.getByRole("button", { name: "Copy Review & Continue" }));
  expect(screen.getByText(/Your feedback has been received/)).toBeVisible();
  if (mode === "missing") expect(screen.getByText(/Google reviews are currently unavailable/)).toBeVisible();
  else expect(screen.getByRole("link", { name: "open Google reviews" })).toHaveAttribute("href", google);
});

it("closes the reserved Google window on save failure without copying or navigating", async () => {
  const close = vi.fn(); const replace = vi.fn(); const copy = vi.fn();
  vi.stubGlobal("open", vi.fn(() => ({ opener: {}, location: { replace }, close })));
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: copy } });
  const original = mocks.request.getMockImplementation()!;
  mocks.request.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? Promise.reject(new Error("Save failed")) : original(path, init));
  mount(<Routes><Route path="/review/:identity" element={<PublicReviewPage />} /></Routes>, "/review/fixed");
  await screen.findByText("Tell us about your experience");
  fireEvent.click(screen.getByRole("radio", { name: "4 stars" }));
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Copy Review & Continue" }));
  await screen.findByRole("alert");
  expect(close).toHaveBeenCalledOnce();
  expect(replace).not.toHaveBeenCalled(); expect(copy).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});
