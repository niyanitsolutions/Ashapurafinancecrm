import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const width = Number(process.env.AFS_QR_WIDTH);
const world = JSON.parse(process.env.AFS_QR_WORLD);
const api = `http://127.0.0.1:${process.env.AFS_QR_API_PORT}`;
const origin = `http://127.0.0.1:${process.env.AFS_QR_UI_PORT}`;
const out = 'frontend/node_modules/.cache/common-qr-validation/browser';
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
let page, context, stage = 'start';
const errors = [];
async function newPage() {
  if (context) await context.close();
  context = await browser.newContext({ viewport: { width, height: 1000 }, reducedMotion: 'reduce' });
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.pathname.startsWith('/api/v1/')) {
      try { return await route.fulfill({ response: await route.fetch({ url: api + url.pathname + url.search }) }); }
      catch { return route.abort().catch(() => {}); }
    }
    return url.origin === origin || url.protocol === 'blob:' ? route.continue() : route.abort();
  });
  page = await context.newPage(); page.on('pageerror', e => errors.push(e.message));
}
async function screenshot(label) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2), `Overflow: ${label} ${width}`);
  await page.screenshot({ path: `${out}/${width}-${label}.png`, fullPage: true, animations: 'disabled' });
}
try {
  await newPage();
  stage = 'owner-login';
  await page.goto(origin + '/login');
  await page.getByRole('button', { name: 'Employee', exact: true }).click();
  await page.getByLabel('Mobile number', { exact: true }).fill('9000000001');
  await page.getByLabel('Password', { exact: true }).fill('OwnerPass1!');
  await page.getByRole('button', { name: 'Log in', exact: true }).click();
  await page.waitForURL(url => url.pathname === '/dashboard');
  stage = 'staff-module';
  await page.goto(origin + '/google-reviews');
  await page.getByText('Average CRM rating / 5', { exact: true }).waitFor();
  await screenshot('overview');
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByLabel('Business name', { exact: true }).waitFor();
  await page.getByLabel('Welcome description', { exact: true }).fill('We welcome all genuine experiences.');
  await page.getByRole('button', { name: 'Save settings', exact: true }).click();
  await screenshot('settings');
  stage = 'suggestions';
  await page.getByRole('button', { name: 'Comment Suggestions', exact: true }).click();
  await page.getByLabel('Prompt', { exact: true }).fill(`What could improve your experience? (${width})`);
  await page.getByRole('button', { name: 'Add prompt', exact: true }).click();
  await page.getByText(`What could improve your experience? (${width})`, { exact: true }).waitFor();
  await screenshot('suggestions');
  stage = 'review-qr';
  await page.getByRole('button', { name: 'QR Codes', exact: true }).click();
  await page.getByAltText('Permanent reviews QR artwork').waitFor();
  const downloadEvent = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download PNG', exact: true }).click();
  const downloaded = await downloadEvent;
  await downloaded.saveAs(`${out}/${width}-review-artwork.png`);
  await screenshot('review-qr');
  const disabledResponse = page.waitForResponse(r => r.url().endsWith('/common-qr/reviews') && r.request().method() === 'PATCH');
  await page.getByRole('button', { name: 'Disable', exact: true }).click();
  assert.equal((await disabledResponse).status(), 200);
  const publicCheck = await page.request.get(`${api}/api/v1/public/reviews/${world.review_id}`);
  assert.equal(publicCheck.status(), 404);
  await page.getByRole('button', { name: 'Reactivate', exact: true }).click();
  await page.getByText('Active', { exact: true }).waitFor();
  stage = 'leads-qr';
  await page.goto(origin + '/leads');
  await page.getByRole('button', { name: 'QR Generate', exact: true }).click();
  await page.getByAltText('Permanent registration QR artwork').waitFor();
  await screenshot('registration-qr');
  const registrationDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download PNG', exact: true }).click();
  await (await registrationDownload).saveAs(`${out}/${width}-registration-artwork.png`);
  for (const rating of [1, 2, 3, 4, 5]) {
    await newPage();
    stage = `public-rating-${rating}`;
    await page.goto(world.review_url);
    await page.getByRole('radiogroup', { name: 'Rating', exact: true }).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Optionally review on Google', exact: true }).count(), 1);
    await page.getByRole('radio', { name: `${rating} star${rating === 1 ? '' : 's'}`, exact: true }).click();
    await page.getByText('Ideas to help describe your experience', { exact: true }).click();
    await page.getByRole('button', { name: `What could improve your experience? (${width}) (en)`, exact: true }).click();
    await page.getByLabel('Your genuine feedback (optional)', { exact: true }).fill(`Customer-edited ${rating}-star genuine browser feedback at ${width}`);
    await page.getByRole('checkbox').check();
    await screenshot(`public-${rating}-before-submit`);
    await page.getByRole('button', { name: 'Submit feedback', exact: true }).click();
    await page.getByRole('dialog').waitFor();
    assert.equal(await page.getByRole('dialog').getByRole('button', { name: 'Optionally review on Google', exact: true }).count(), 1);
    await screenshot(`public-${rating}-thank-you`);
  }
  stage = 'existing-login-entry';
  await newPage();
  await page.goto(world.registration_url);
  await page.waitForURL(url => url.pathname === '/login');
  assert.equal(await page.getByLabel('Registered mobile number', { exact: true }).count(), 1);
  assert(await page.evaluate(() => !!sessionStorage.getItem('afs_registration_qr_entry')));
  await screenshot('registration-entry-login');
  const scanner = await page.evaluate(async () => typeof BarcodeDetector === 'undefined' ? [] : BarcodeDetector.getSupportedFormats());
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ width, ratings: 5, identical_google_choice: true, lifecycle: true, registration_entry: true, barcode_detector_formats: scanner }));
} catch (e) {
  if (page) { await page.screenshot({ path: `${out}/${width}-failure.png`, fullPage: true }).catch(() => {}); await writeFile(`${out}/${width}-failure.txt`, await page.locator('body').innerText().catch(() => 'closed')); }
  throw new Error(`${stage}: ${e.stack || e}`);
} finally { await browser.close(); }
