// Run against a locally built preview; API fixtures isolate responsive UI checks.
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { mkdir } from "node:fs/promises";
import { chromium } from "../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs";

const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
const output = new URL("../frontend/node_modules/.cache/employee-transfers/", import.meta.url);
await mkdir(output, { recursive: true });
const transfer = { id: "123456789012345678901234", entity: "lead", record_id: "223456789012345678901234", code: "AFS-LEAD-000003", customer_name: "Synthetic Customer", direction: "Incoming", sender_name: "Employee A", recipient_name: "Employee C", created_at: "2026-12-08T09:00:00Z", reason: "Document follow-up", status: "accepted", can_update: true, can_transfer: true, sequence: 1, daily: { customer_number: "9820000000", loan_type: "Personal Loan", bank: "Test Bank", status: "FOLLOW UP PENDING", remarks: "Review documents", due_date: "2026-12-09" } };
try {
  for (const width of [390, 768, 1366]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.addInitScript(() => localStorage.setItem("afs_refresh_token", "synthetic-refresh"));
    await page.route("**/api/v1/**", async route => {
      const url = new URL(route.request().url());
      let data = [];
      if (url.pathname.endsWith("/auth/refresh")) data = { access_token: "synthetic-token", refresh_token: "synthetic-refresh" };
      else if (url.pathname.endsWith("/auth/profile")) data = { user_id: "employee-c-user", role: "employee", name: "Employee C", mobile: "9810000002", must_change_password: false };
      else if (url.pathname.endsWith("/my-permissions")) data = { grants: {}, catalog: {} };
      else if (url.pathname.endsWith("/identity")) data = { employee_id: "employee-c" };
      else if (url.pathname.endsWith("/eligibility")) data = [{ ...transfer, requested_entity: "lead", requested_id: transfer.record_id, eligible: true, version: 2 }];
      else if (url.pathname.endsWith("/employees")) data = [{ id: "323456789012345678901234", name: "Employee B", code: "EMP-B" }];
      else if (url.pathname.endsWith("/history")) data = [transfer];
      else if (url.pathname.endsWith("/follow-up")) data = { ...transfer.daily, id: "423456789012345678901234", lead_id: transfer.record_id, working_key: `lead:${transfer.record_id}`, date: "2026-12-08", remarks_date: "2026-12-08", employee_name: "Employee C", assigned_to: "employee-c", next_action: "Call customer", customer_name: transfer.customer_name, version: 2, banks: [] };
      else if (url.pathname.endsWith("/lookups")) data = { employees: [{ id: "employee-c", name: "Employee C" }], self_id: "employee-c", self_name: "Employee C", cases: [], leads: [] };
      else if (url.pathname.endsWith("/options/status")) data = [{ id: "status", value: "FOLLOW UP PENDING", name: "FOLLOW UP PENDING", color: "#FFFFFF", is_active: true }];
      else if (url.pathname.endsWith("/employee-transfers")) data = route.request().method() === "POST" ? { count: 1 } : { items: [transfer], total: 1 };
      await route.fulfill({ json: { success: true, data, error: null, meta: null } });
    });
    for (const path of ["/leads/transferred", "/daily-operations/transferred"]) {
      await page.goto(`http://127.0.0.1:18786${path}`);
      await page.getByRole("button", { name: "View History" }).waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true, `${path} overflows at ${width}`);
      await page.getByRole("button", { name: "Transfer", exact: true }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("option", { name: "Employee B (EMP-B)" }).waitFor({ state: "attached" });
      const box = await dialog.boundingBox();
      assert(box.x >= 0 && box.x + box.width <= width, `Dialog overflows at ${width}`);
      await page.screenshot({ path: fileURLToPath(new URL(`transfer-${width}-${path.includes("daily") ? "daily" : "leads"}.png`, output)) });
      await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
      await page.getByRole("button", { name: "Update", exact: true }).click();
      await page.getByRole("dialog").getByRole("button", { name: "Save changes", exact: true }).waitFor();
      assert.equal(await page.getByRole("button", { name: "Manage status options" }).count(), 0);
      await page.getByRole("dialog").getByRole("button", { name: "Cancel", exact: true }).click();
    }
    assert.deepEqual(errors, []);
    await page.close();
    console.log(`PASS ${width}px: both transfer tabs, dialog, existing Update form, no document overflow or runtime errors`);
  }
} finally {
  await browser.close();
}
