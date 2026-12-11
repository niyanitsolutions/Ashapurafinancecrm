import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs";

const seed = JSON.parse(process.env.AFS_FINAL_ASSIGNMENT_SEED);
const origin = "http://127.0.0.1:18792", api = "http://127.0.0.1:18791/api/v1";
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
await mkdir("docs/screenshots/auto-assignment-final", { recursive: true });
let active;
try {
  for (const [index, width] of [390, 768, 1366].entries()) {
    const context = await browser.newContext({ viewport: { width, height: 1000 } });
    await context.route("**/api/v1/**", async route => {
      const url = new URL(route.request().url());
      await route.continue({ url: "http://127.0.0.1:18791" + url.pathname + url.search });
    });
    const login = await context.request.post(api + "/auth/login", { data: { mobile: seed.ownerMobile, password: "InitialPass1!" } });
    assert.equal(login.status(), 200);
    const auth = (await login.json()).data;
    await context.addInitScript(token => { if (!localStorage.getItem("afs_refresh_token")) localStorage.setItem("afs_refresh_token", token); }, auth.refresh_token);
    const page = await context.newPage(); active = page;
    const errors = []; page.on("pageerror", error => errors.push(error.message));
    await page.goto(origin + "/settings/auto-assignment");
    const nextName = seed.names[(7 + index) % 2];
    const freshCard = page.getByRole("article", { name: "Fresh Leads rotation", exact: true });
    const documentCard = page.getByRole("article", { name: "Document Collection rotation", exact: true });
    if (index === 0) {
      await page.getByText(/The saved employee pool contains duplicate IDs/).waitFor();
      await documentCard.getByText("No available assignee", { exact: true }).waitFor();
      if (process.env.AFS_EMPLOYEE_IDENTITY_BROWSER !== "1") await page.screenshot({ path: "docs/screenshots/auto-assignment-final/owner-invalid-pool-390.png", fullPage: true });
      const lucky = page.getByRole("checkbox", { name: "Lucky Kumar", exact: true });
      await lucky.setChecked(false); await lucky.setChecked(true);
      const saving = page.waitForResponse(response => response.url().endsWith("/leads/auto-assignment") && response.request().method() === "PUT");
      await page.getByRole("button", { name: "Save settings", exact: true }).click();
      const saved = await saving; assert.equal(saved.status(), 200);
      assert.deepEqual((await saved.json()).data.employee_ids, seed.pool);
      await page.waitForFunction(() => ![...document.querySelectorAll("button")].find(button => button.textContent.trim() === "Save settings")?.disabled);
    }
    await documentCard.getByText(nextName, { exact: true }).waitFor();
    await freshCard.getByText(nextName, { exact: true }).waitFor();
    if (process.env.AFS_EMPLOYEE_IDENTITY_BROWSER === "1") {
      await page.getByText("Verification: pending verification", { exact: true }).waitFor();
      assert.equal(await page.getByText("Login account: Linked · Available", { exact: true }).count(), 2);
      assert.equal(await page.getByText("Fresh Leads: Eligible", { exact: true }).count(), 2);
      assert.equal(await page.getByText("Document Collection: Eligible", { exact: true }).count(), 2);
      assert.equal(await page.getByText(/Employee login required/).count(), 0);
    }
    for (const [name, order] of [["Lucky Kumar", [seed.pool[1], seed.pool[0]]], ["Anand", seed.pool]]) {
      await page.getByRole("button", { name: `Move ${name} up`, exact: true }).click();
      await page.getByText("Unsaved changes", { exact: true }).waitFor();
      const saving = page.waitForResponse(response => response.url().endsWith("/leads/auto-assignment") && response.request().method() === "PUT");
      await page.getByRole("button", { name: "Save settings", exact: true }).click();
      const saved = await saving; assert.equal(saved.status(), 200);
      assert.deepEqual((await saved.json()).data.employee_ids, order);
      await page.getByText("Assignment settings saved.", { exact: true }).waitFor();
      await page.waitForFunction(() => ![...document.querySelectorAll("button")].find(button => button.textContent.trim() === "Save settings")?.disabled);
    }
    // The next identity survives reorder and save; UI reads it from the backend.
    await documentCard.getByText(nextName, { exact: true }).waitFor();
    const enabled = page.getByRole("checkbox", { name: "Enable automatic assignment", exact: true });
    for (const value of [false, true]) {
      await enabled.setChecked(value);
      const saving = page.waitForResponse(response => response.url().endsWith("/leads/auto-assignment") && response.request().method() === "PUT");
      await page.getByRole("button", { name: "Save settings", exact: true }).click();
      const saved = await saving; assert.equal(saved.status(), 200); assert.equal((await saved.json()).data.enabled, value);
      await page.waitForFunction(() => ![...document.querySelectorAll("button")].find(button => button.textContent.trim() === "Save settings")?.disabled);
    }
    await page.getByLabel("Eligibility context", { exact: true }).selectOption("insurance");
    await documentCard.getByText(/Anand is skipped: Required product module access/).waitFor();
    await page.getByLabel("Eligibility context", { exact: true }).selectOption("loan");
    await documentCard.getByText(nextName, { exact: true }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    if (process.env.AFS_EMPLOYEE_IDENTITY_BROWSER !== "1") await page.screenshot({ path: `docs/screenshots/auto-assignment-final/owner-${width}.png`, fullPage: true });
    await page.getByRole("button", { name: /Historical \/ unmarked \(/ }).click();
    const historical = page.getByRole("link", { name: `Open lead ${seed.reviewId}`, exact: true });
    await historical.waitFor();
    await historical.locator("..").getByRole("button", { name: "Preview retry", exact: true }).click();
    const preview = page.getByRole("dialog", { name: "Confirm unassigned intake retry", exact: true });
    await preview.waitFor();
    await preview.getByRole("button", { name: "Cancel", exact: true }).click();

    for (const [path, rows] of [["/leads", seed.fresh], ["/leads/document-collection", seed.documents]]) {
      await page.goto(origin + path);
      for (const source of rows) {
        const row = page.getByRole("row").filter({ hasText: source.name });
        await row.waitFor(); assert.equal(await row.getByText(source.employee, { exact: true }).count(), 1);
      }
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    }
    const createdLead = await context.request.post(api + "/leads", { headers: { Authorization: `Bearer ${auth.access_token}` }, data: { ...seed.freshBody, full_name: `Final fresh ${width}`, mobile: `982100${String(width).padStart(4, "0")}` } });
    assert.equal(createdLead.status(), 200, await createdLead.text());
    assert.equal((await createdLead.json()).data.assigned_to, seed.pool[(7 + index) % 2]);
    await page.getByRole("button", { name: "+ Add Customer", exact: true }).click();
    const intake = page.getByRole("dialog", { name: "Add Customer", exact: true });
    await intake.getByRole("button", { name: /Rotation Personal Loan/ }).click();
    await intake.getByLabel("Customer mobile", { exact: true }).fill(`982200${String(width).padStart(4, "0")}`);
    await intake.getByLabel(/^Loan Amount/).fill("70000");
    await intake.getByLabel("Full Name", { exact: true }).fill(`Final document ${width}`);
    assert.equal(await intake.getByLabel("Assign to", { exact: true }).inputValue(), "");
    const submission = page.waitForResponse(response => response.url().endsWith("/staff-customer-intake") && response.request().method() === "POST");
    await intake.getByRole("button", { name: "Save Draft", exact: true }).click();
    const response = await submission; assert.equal(response.status(), 200, await response.text());
    assert.equal((await response.json()).data.assigned_to, seed.pool[(7 + index) % 2]);
    await page.getByRole("dialog", { name: "Application details", exact: true }).waitFor();
    await page.keyboard.press("Escape");
    await page.reload();
    const savedRow = page.getByRole("row").filter({ hasText: `Final document ${width}` });
    await savedRow.getByText(nextName, { exact: true }).waitFor();
    assert.deepEqual(errors, []);
    await context.unrouteAll({ behavior: "wait" });
    await context.close();
    console.log(`PASS ${width}px: duplicate-pool UI repair, saved pool and reorder, independent backend next owners, eligibility explanation, pause/resume, historical preview/cancel, persisted Fresh and Add Customer ownership, refresh`);
  }
} catch (error) {
  console.error("Failed route", active?.url());
  await active?.screenshot({ path: "frontend/node_modules/.cache/final-assignment-failure.png", fullPage: true }).catch(() => {});
  throw error;
} finally {
  await browser.close();
}
