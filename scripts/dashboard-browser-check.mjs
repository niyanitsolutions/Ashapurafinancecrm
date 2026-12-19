import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const width = Number(process.env.AFS_DASHBOARD_WIDTH);
const world = JSON.parse(process.env.AFS_DASHBOARD_WORLD);
const api = `http://127.0.0.1:${process.env.AFS_DASHBOARD_API_PORT}`;
const modern = `http://127.0.0.1:${process.env.AFS_DASHBOARD_UI_PORT}`;
const baseline = `http://127.0.0.1:${process.env.AFS_DASHBOARD_BASELINE_PORT}`;
const out = 'frontend/node_modules/.cache/dashboard-validation/browser';
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
let context, page, token, origin, stage = 'startup';
const failures = [], requests = [], profiles = [];
let pending = 0;

async function settled() {
  for (let i = 0; i < 400 && pending; i++) await new Promise(resolve => setTimeout(resolve, 50));
  assert.equal(pending, 0, 'Requests did not settle');
}
async function session(target, mobile, password) {
  if (context) { await context.unrouteAll({ behavior: 'ignoreErrors' }); await context.close(); }
  origin = target; pending = 0;
  context = await browser.newContext({ viewport: { width, height: 1000 }, reducedMotion: 'reduce' });
  await context.route('**/*', async route => {
    const request = route.request(); const url = new URL(request.url());
    if (url.pathname.startsWith('/api/v1/')) {
      const start = Date.now(); pending++;
      try {
        const response = await route.fetch({ url: api + url.pathname + url.search });
        requests.push({ at: start, path: url.pathname, status: response.status(), duration_ms: Date.now() - start });
        if (response.status() >= 500) failures.push(`${url.pathname}: ${response.status()}`);
        if (url.pathname === '/api/v1/auth/login') token = (await response.json()).data?.access_token;
        await route.fulfill({ response });
      } catch (error) { if (!/closed|disposed|aborted/i.test(error.message)) throw error; }
      finally { pending--; }
      return;
    }
    return url.origin === origin ? route.continue() : route.abort();
  });
  page = await context.newPage(); page.on('pageerror', error => failures.push(error.message));
  await page.goto(origin + '/login');
  await page.getByRole('button', { name: 'Employee', exact: true }).click();
  await page.getByLabel('Mobile number', { exact: true }).fill(mobile);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Log in', exact: true }).click();
  await page.waitForURL(url => url.pathname === '/dashboard');
  await settled();
}
async function profile(label, action, ready) {
  const start = Date.now(); await action(); await ready(); await settled();
  const end = Date.now(); const calls = requests.filter(request => request.at >= start && request.at <= end);
  profiles.push({ label, start_ms: start, end_ms: end, load_ms: end - start, api_requests: calls.length,
    report_api_requests: calls.filter(request => /\/dashboard(?!\/(nav|layout|notifications|search))|\/daily-operations\/follow-ups$|\/referral-partners\/portal\/metrics$|\/leads\/auto-assignment$/.test(request.path)).length,
    slowest_api_ms: Math.max(0, ...calls.map(request => request.duration_ms)),
    endpoint_timings: calls.filter(request => request.path.includes('/dashboard/') || request.path.endsWith('/dashboard')).map(({ path, duration_ms, status }) => ({ path, duration_ms, status })) });
}
async function screenShot(label) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2), `Page overflow at ${width} (${label})`);
  await page.screenshot({ path: `${out}/${width}-${label}.png`, fullPage: false });
}
async function total(value) { await page.locator(`[aria-label="Total leads: ${value}"]`).waitFor(); }

try {
  stage = 'baseline';
  await session(baseline, '9000000001', 'OwnerPass1!');
  await profile('baseline-current-month', () => page.reload(), () => page.getByRole('heading', { name: 'Performance overview' }).waitFor());
  await screenShot('baseline');
  stage = 'modern-owner';
  await session(modern, '9000000001', 'OwnerPass1!');
  await profile('redesign-current-month', () => page.reload(), () => page.getByRole('heading', { name: 'Employee performance', exact: true }).waitFor());
  assert.equal(await page.getByLabel('Date range', { exact: true }).inputValue(), 'this_month');
  assert.equal(await page.getByLabel('Employee', { exact: true }).inputValue(), '');
  await screenShot('owner');
  stage = 'all-time';
  await profile('all-time-filter', () => page.getByLabel('Date range', { exact: true }).selectOption('all_time'), () => total(world.total));
  stage = 'employee-filter';
  await profile('employee-filter', () => page.getByLabel('Employee', { exact: true }).selectOption(world.employee_id), () => total(world.own_total));
  const table = page.getByRole('table', { name: 'Employee metrics for the selected dashboard filters' });
  await table.locator('tbody tr').waitFor();
  assert.equal(await table.locator('tbody tr').count(), 1);
  await screenShot('employee-filter');
  stage = 'exact-records-and-back';
  await page.getByRole('button', { name: 'View Total leads records', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('link', { name: 'Open record' }).first().waitFor();
  assert.equal(await dialog.getByRole('link', { name: 'Open record' }).count(), 20);
  await dialog.getByRole('button', { name: 'Next', exact: true }).click();
  await dialog.getByText(/page 2/).waitFor();
  await dialog.getByRole('link', { name: 'Open record' }).first().click();
  await page.waitForURL(url => /^\/leads\/[a-f0-9]{24}$/.test(url.pathname));
  await settled(); await page.goBack();
  await page.getByRole('heading', { name: 'Business overview' }).waitFor();
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  assert.equal(await page.getByLabel('Date range', { exact: true }).inputValue(), 'all_time');
  assert.equal(await page.getByLabel('Employee', { exact: true }).inputValue(), world.employee_id);
  await total(world.own_total);
  stage = 'custom-date';
  await page.getByLabel('Date range', { exact: true }).selectOption('custom');
  await page.getByLabel('From date', { exact: true }).fill(world.today);
  await page.getByLabel('To date', { exact: true }).fill(world.today);
  await total(world.own_total); await settled();
  await page.getByRole('button', { name: 'Refresh dashboard', exact: true }).click(); await settled();
  await screenShot('custom');
  stage = 'chart-drill-downs';
  const leadRegion = page.getByRole('region', { name: 'Lead pipeline', exact: true });
  await leadRegion.getByRole('button', { name: /^fresh / }).click();
  await page.getByRole('dialog').getByRole('link', { name: 'Open record' }).first().waitFor();
  await page.keyboard.press('Escape');
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  const point = leadRegion.getByRole('button', { name: /^Filter to / }).first();
  await point.scrollIntoViewIfNeeded();
  await point.focus(); await page.keyboard.press('Enter'); await settled();
  assert.equal(await page.getByLabel('Date range', { exact: true }).inputValue(), 'custom');
  await total(world.own_total);
  stage = 'employee-security';
  await session(modern, world.employee_mobile, 'InitialPass1!');
  await page.getByLabel('Date range', { exact: true }).selectOption('all_time');
  await total(world.own_total); await settled();
  assert.equal(await page.getByLabel('Employee', { exact: true }).count(), 0);
  assert.equal(await page.getByRole('heading', { name: 'Commission & partner payments', exact: true }).count(), 0);
  const denied = await page.evaluate(async ({ token, other }) => {
    const headers = { Authorization: 'Bearer ' + token };
    const results = await Promise.all(['/dashboard/analytics?employee=' + other, '/dashboard/analytics/employees', '/dashboard/analytics/records?metric=commission_outstanding'].map(async path => (await fetch('/api/v1' + path, { headers })).status));
    return results;
  }, { token, other: world.other_employee_id });
  assert.deepEqual(denied, [403, 403, 422]);
  await screenShot('employee');
  assert.deepEqual(failures, []);
  process.stdout.write(JSON.stringify({ width, journeys: 8, profiles, failures }));
} catch (error) {
  if (page) await page.screenshot({ path: `${out}/${width}-failure.png` }).catch(() => {});
  process.stderr.write(JSON.stringify({ stage, error: error.message, stack: error.stack, failures }));
  process.exitCode = 1;
} finally { if (context) await context.close(); await browser.close(); }
