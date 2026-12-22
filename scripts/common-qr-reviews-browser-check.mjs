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
    const review = rating === 2 ? 'Loan processing was delayed.' : rating === 5 ? 'Excellent service. The team explained everything clearly and helped me with my loan.' : `Customer-edited ${rating}-star genuine browser feedback at ${width}`;
    await page.goto(world.review_url);
    await page.getByRole('radiogroup', { name: 'Rating', exact: true }).waitFor();
    assert.equal(await page.getByRole('button', { name: /Google|Copy Review/ }).count(), 0);
    await page.getByRole('radio', { name: `${rating} star${rating === 1 ? '' : 's'}`, exact: true }).click();
    assert.equal(await page.getByRole('button', { name: /Google|Copy Review/ }).count(), rating >= 4 ? 1 : 0);
    await page.getByText('Ideas to help describe your experience', { exact: true }).click();
    await page.getByRole('button', { name: `What could improve your experience? (${width}) (en)`, exact: true }).click();
    await page.getByLabel('Your genuine feedback (optional)', { exact: true }).fill(review);
    await page.getByRole('checkbox').check();
    await screenshot(`public-${rating}-before-submit`);
    if (rating === 5) await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin });
    await page.evaluate(realClipboard => {
      window.open = () => null;
      if (!realClipboard) Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async text => { window.__copiedReview = text; } } });
    }, rating === 5);
    if (rating === 1) {
      const failure = async route => route.request().method() === 'POST'
        ? route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: { code: 'test_failure', message: 'Please retry your feedback.' } }) })
        : route.fallback();
      await page.route('**/api/v1/public/reviews/*', failure);
      await page.getByRole('button', { name: 'Submit feedback', exact: true }).click();
      await page.getByRole('alert').waitFor();
      assert.equal(await page.getByRole('dialog').count(), 0);
      assert.equal(await page.getByLabel('Your genuine feedback (optional)', { exact: true }).inputValue(), review);
      await screenshot('public-api-error');
      await page.unroute('**/api/v1/public/reviews/*', failure);
    }
    await page.getByRole('button', { name: rating >= 4 ? 'Copy Review & Continue' : 'Submit feedback', exact: true }).click();
    await page.getByRole('dialog').waitFor();
    await page.getByText('Your feedback has been received.', { exact: true }).waitFor();
    const dialog = page.getByRole('dialog');
    await page.waitForFunction(() => {
      const box = document.querySelector('[role="dialog"]')?.getBoundingClientRect();
      return box && Math.abs(box.y + box.height / 2 - innerHeight / 2) < 5;
    });
    const box = await dialog.boundingBox();
    assert(Math.abs(box.y + box.height / 2 - 500) < 5, `Dialog not centered: ${rating}`);
    await screenshot(`public-${rating}-thank-you`);
    if (rating <= 3) {
      assert.equal(await dialog.getByRole('button', { name: 'Copy Review & Continue' }).count(), 0);
      assert.equal(await dialog.getByRole('link').count(), 0);
      continue;
    }
    await page.getByText(/Review copied/).waitFor();
    assert.equal(await page.evaluate(realClipboard => realClipboard ? navigator.clipboard.readText() : window.__copiedReview, rating === 5), review);
    assert.equal(await page.getByRole('link', { name: 'open Google reviews' }).getAttribute('href'), 'https://search.google.com/local/writereview?placeid=ChIJkZAbnW9trjsR0TuzT-aQ');
    if (rating >= 4) {
      await page.evaluate(mode => {
        Object.defineProperty(navigator, 'clipboard', { configurable: true, value: mode === 4 ? undefined : { writeText: async () => { throw new Error('permission denied'); } } });
        if (mode === 5) window.open = () => { throw new Error('navigation unavailable'); };
      }, rating);
      await page.getByRole('button', { name: 'Copy Review & Continue', exact: true }).click();
      assert.equal(await page.getByLabel(/select and copy/).inputValue(), review);
      await screenshot(`public-${rating}-manual-copy`);
    }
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
  console.log(JSON.stringify({ width, ratings: 5, rating_specific_actions: true, lifecycle: true, registration_entry: true, barcode_detector_formats: scanner }));
} catch (e) {
  if (page) { await page.screenshot({ path: `${out}/${width}-failure.png`, fullPage: true }).catch(() => {}); await writeFile(`${out}/${width}-failure.txt`, await page.locator('body').innerText().catch(() => 'closed')); }
  throw new Error(`${stage}: ${e.stack || e}`);
} finally { await browser.close(); }
