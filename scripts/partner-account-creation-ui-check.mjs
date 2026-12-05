import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin = `http://127.0.0.1:${process.env.AFS_PARTNER_UI_PORT}`;
const api = `http://127.0.0.1:${process.env.AFS_PARTNER_API_PORT}`;
const output = 'docs/screenshots/partner-account-creation';
await mkdir(output, {recursive: true});
const browser = await chromium.launch({executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
const results = [];
let stage = 'startup';
let activePage;
try {
  for (let attempt = 0; attempt < 120; attempt++) {
    try { if ((await fetch(origin, {signal: AbortSignal.timeout(1000)})).ok) break; } catch {}
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  for (const [index, width] of [390, 768, 1366].entries()) {
    const context = await browser.newContext({viewport: {width, height: 1000}, reducedMotion: 'reduce'});
    const errors = [];
    let token;
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (!url.pathname.startsWith('/api/v1/')) return url.origin === origin ? route.continue() : route.abort();
      try {
        const response = await route.fetch({url: api + url.pathname + url.search});
        if (url.pathname.endsWith('/auth/login')) {
          const body = await response.json();
          if (body.data?.access_token) token = body.data.access_token;
        }
        await route.fulfill({response});
      } catch { await route.abort().catch(() => {}); }
    });
    const page = await context.newPage();
    activePage = page;
    page.on('pageerror', error => errors.push(error.message));
    async function login(mobile, password, destination) {
      await page.evaluate(() => localStorage.clear()).catch(() => {});
      await page.goto(origin + '/login');
      await page.getByRole('tab', {name: 'Employee / Partner', exact: true}).click();
      await page.locator('#internal-mobile').fill(mobile);
      await page.locator('#internal-password').fill(password);
      await page.getByRole('button', {name: 'Log in', exact: true}).click();
      await page.waitForURL('**' + destination);
    }
    async function navigate(path) {
      await page.evaluate(path => {
        history.pushState({}, '', path);
        dispatchEvent(new PopStateEvent('popstate'));
      }, path);
    }
    stage = `owner-${width}`;
    await login('9000000001', 'OwnerPass1!', '/dashboard');
    await navigate('/referral-partners');
    await page.getByRole('button', {name: '+ Create Partner Account', exact: true}).first().click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Full Name', {exact: true}).fill(`Browser Partner ${width}`);
    const mobile = `97000004${String(index).padStart(2, '0')}`;
    await dialog.getByLabel('Mobile Number', {exact: true}).fill(mobile);
    await dialog.getByLabel('Initial Password', {exact: true}).fill('PartnerPass1!');
    await dialog.getByLabel('Confirm Password', {exact: true}).fill('MismatchPass1!');
    await dialog.getByRole('button', {name: 'Create Account', exact: true}).click();
    await dialog.getByText('Password confirmation does not match.', {exact: true}).waitFor();
    await dialog.getByRole('button', {name: 'Generate Temporary Password', exact: true}).click();
    const temporary = await dialog.getByLabel('Initial Password', {exact: true}).inputValue();
    await dialog.getByRole('button', {name: 'Hide passwords', exact: true}).click();
    assert.equal(await dialog.getByLabel('Initial Password', {exact: true}).getAttribute('type'), 'password');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.screenshot({path: `${output}/owner-create-${width}.png`, fullPage: true, animations: 'disabled'});
    const responseReady = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/referral-partners' && r.request().method() === 'POST');
    await dialog.getByRole('button', {name: 'Create Account', exact: true}).click();
    const created = await responseReady;
    assert.equal(created.status(), 200, await created.text());
    await page.getByText(/Partner account created/).waitFor();
    assert.equal(await page.getByText(temporary, {exact: true}).count(), 0);
    stage = `employee-${width}`;
    await login('9500000400', 'InitialPass1!', '/dashboard');
    await navigate('/referral-partners');
    await page.getByText(`Browser Partner ${width}`, {exact: true}).waitFor();
    assert.equal(await page.getByRole('button', {name: /Create/}).count(), 0);
    const denied = await page.evaluate(async ({token, mobile}) => {
      const response = await fetch('/api/v1/referral-partners', {
        method: 'POST', headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'},
        body: JSON.stringify({full_name: 'Denied Employee Action', mobile, initial_password: 'PartnerPass1!', confirm_password: 'PartnerPass1!'}),
      });
      return response.status;
    }, {token, mobile: `97000005${String(index).padStart(2, '0')}`});
    assert.equal(denied, 403);
    stage = `partner-${width}`;
    await login(mobile, temporary, '/force-change-password');
    await page.getByLabel('Temporary Password', {exact: true}).fill(temporary);
    await page.getByLabel('New Password', {exact: true}).fill(temporary);
    await page.getByLabel('Confirm New Password', {exact: true}).fill(temporary);
    await page.getByRole('button', {name: 'Set Password', exact: true}).click();
    await page.getByText('New password must differ from your current password.', {exact: true}).waitFor();
    assert.equal(new URL(page.url()).pathname, '/force-change-password');
    await page.getByLabel('New Password', {exact: true}).fill('ChangedPass2!');
    await page.getByLabel('Confirm New Password', {exact: true}).fill('ChangedPass2!');
    await page.getByRole('button', {name: /Set|Change|Save|Update/}).click();
    await page.waitForURL('**/referral-portal/kyc');
    assert.deepEqual(errors, []);
    results.push({width, owner_created: true, employee_denied: true, partner_changed_password: true, horizontal_overflow: false});
    await context.close();
  }
  await writeFile(`${output}/results.json`, JSON.stringify(results, null, 2) + '\n');
  console.log(JSON.stringify(results));
} catch (error) {
  console.error(stage, error);
  if (activePage) console.error('Page:', activePage.url(), (await activePage.locator('body').innerText()).slice(0, 1200));
  process.exitCode = 1;
} finally {
  await browser.close();
}
