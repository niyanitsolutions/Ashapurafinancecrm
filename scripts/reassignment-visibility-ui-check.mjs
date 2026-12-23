import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

// All API traffic is redirected to the disposable fixture server, including URLs
// embedded in the production bundle. No production request is permitted.
const origin = `http://127.0.0.1:${process.env.AFS_REASSIGN_UI_PORT}`;
const api = `http://127.0.0.1:${process.env.AFS_REASSIGN_API_PORT}`;
const data = JSON.parse(process.env.AFS_REASSIGN_FIXTURE);
const output = 'frontend/node_modules/.cache/reassignment-visibility';
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
let context, page, token;
const errors = [];
async function login(mobile, password, width) {
  assert.equal((await fetch(api + '/__test/reassignment-login-reset', { method: 'POST' })).status, 200);
  if (context) await context.close();
  context = await browser.newContext({ viewport: { width, height: 950 }, reducedMotion: 'reduce' });
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.pathname.startsWith('/api/v1/')) {
      if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: {
        'access-control-allow-origin': origin,
        'access-control-allow-methods': 'GET,POST,PATCH,PUT,DELETE,OPTIONS',
        'access-control-allow-headers': route.request().headers()['access-control-request-headers'] || 'authorization,content-type',
      } });
      const response = await route.fetch({ url: api + url.pathname + url.search });
      if (url.pathname === '/api/v1/auth/login') token = (await response.json()).data?.access_token;
      return route.fulfill({ response, headers: { ...response.headers(), 'access-control-allow-origin': origin } });
    }
    return url.origin === origin ? route.continue() : route.abort();
  });
  page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + '/login');
  await page.getByRole('button', { name: 'Employee', exact: true }).click();
  await page.getByLabel('Mobile number', { exact: true }).fill(mobile);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Log in', exact: true }).click();
  await page.waitForURL(url => !url.pathname.includes('login'));
}
async function request(path) {
  return page.evaluate(async ({ path, token }) => {
    const response = await fetch('/api/v1' + path, { headers: { Authorization: 'Bearer ' + token } });
    return { status: response.status, body: await response.json() };
  }, { path, token });
}
async function reassign(index, fail = false) {
  await page.goto(origin + `/applications/${data.app.id}?from=document-collection`);
  const select = page.getByLabel('Assign to', { exact: true });
  await select.locator(`option[value="${data.ids[index]}"]`).waitFor({ state: 'attached' });
  await select.selectOption(data.ids[index]);
  if (fail) await context.route(`**/api/v1/applications/${data.app.id}/assign`, route => route.request().method() === 'OPTIONS' ? route.fallback() : route.fulfill({ status: 409, headers: { 'access-control-allow-origin': origin }, json: { success: false, data: null, error: { code: 'assignment_conflict', message: 'Synthetic assignment conflict' }, meta: null } }));
  await page.getByRole('button', { name: 'Assign', exact: true }).click();
  await page.getByText(fail ? 'Synthetic assignment conflict' : 'Application assigned.', { exact: true }).waitFor();
  const detail = await request(`/applications/${data.app.id}`);
  assert.equal(detail.status, 200);
  if (!fail) assert.equal(detail.body.data.assigned_to, data.ids[index]);
}
async function employee(index, width, visible) {
  await login(`900008000${index + 1}`, 'InitialPass1!', width);
  await page.goto(origin + '/leads/document-collection?search=' + encodeURIComponent(data.app.application_code));
  if (visible) await page.getByText(data.app.application_code, { exact: true }).first().waitFor();
  else await page.getByText('No matching customers or applications.', { exact: true }).waitFor();
  await page.reload();
  if (visible) await page.getByText(data.app.application_code, { exact: true }).first().waitFor();
  else await page.getByText('No matching customers or applications.', { exact: true }).waitFor();
  const detail = await request(`/applications/${data.app.id}`);
  assert.equal(detail.status, visible ? 200 : 403);
  const apps = await request('/applications');
  assert.equal(apps.status, 200);
  assert.equal(apps.body.data.some(app => app.id === data.app.id), visible);
  await page.screenshot({ path: `${output}/${width}-employee-${index}.png`, fullPage: true });
}
const results = [];
try {
  for (const width of [390, 1366]) {
    await login('9000000001', 'OwnerPass1!', width);
    await reassign(1);
    await reassign(2, true);
    assert.equal((await request(`/applications/${data.app.id}`)).body.data.assigned_to, data.ids[1]);
    await employee(0, width, false);
    await employee(1, width, true);
    await login('9000000001', 'OwnerPass1!', width);
    await reassign(2);
    await employee(1, width, false);
    await employee(2, width, true);
    results.push({ width, owner_reassignment: true, old_employee_denied: true, new_employee_visible: true, third_employee_visible: true, refresh: true, failure_preserves_owner: true });
  }
  assert.deepEqual(errors, []);
  await writeFile(`${output}/browser-results.json`, JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results));
} catch (error) {
  if (page) await page.screenshot({ path: `${output}/failure.png`, fullPage: true });
  console.error(JSON.stringify({ error: error.message, url: page?.url(), alerts: page ? await page.getByRole('alert').allTextContents() : [] }));
  process.exitCode = 1;
} finally { if (context) await context.close(); await browser.close(); }
