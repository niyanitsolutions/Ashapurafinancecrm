// Local component harness with synthetic API responses; never uses production services.
import assert from 'node:assert/strict';
import { mkdir, writeFile, unlink } from 'node:fs/promises';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const directory = 'frontend/.tmp/partner-kyc-fix';
await mkdir(directory, { recursive: true });
await writeFile(`${directory}/index.html`, '<div id="root"></div><script type="module" src="/.tmp/partner-kyc-fix/main.tsx"></script>');
await writeFile(`${directory}/main.tsx`, `import React from 'react';
import {createRoot} from 'react-dom/client';
import {MemoryRouter} from 'react-router-dom';
import {PartnerKycPage} from '/src/features/referral_partner_management/pages/PartnerKycPage';
import {PartnerKycAdminPage} from '/src/features/referral_partner_management/pages/PartnerKycAdminPage';
import '/src/index.css';
const admin=location.search.includes('admin');
createRoot(document.getElementById('root')!).render(<MemoryRouter initialEntries={[admin?'/referral-partners/kyc/configuration':'/referral-portal/kyc']}><div style={{padding:16}}>{admin?<PartnerKycAdminPage/>:<PartnerKycPage/>}</div></MemoryRouter>);`);
const field = (key, label, field_type, extra = {}) => ({ key, label, field_type, required: false, hidden: false, help_text: '', options: [], allowed_types: ['application/pdf', 'image/png', 'image/jpeg'], max_size_mb: 5, ...extra });
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
const results = [];
try {
  for (const width of [390, 1366]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    let form = { id: 'form-1', form_version: 1, fields: [field('full_name', 'Full name', 'text'), field('consent', 'Private consent', 'checkbox', { required: true }), field('address', 'Address', 'text'), field('pan', 'PAN document', 'file', { required: true })], agreement_required: false, agreement_ids: [], aadhaar_format: 'either', retention_days: 365, retention_policy: 'Synthetic private retention policy', retention_policy_approved: true };
    const record = { version: 1, status: 'pending', partner_id: 'partner', identity: { full_name: 'Synthetic Partner', mobile: '9700030001' }, answers: {}, documents: [], document_ids: {}, accepted_agreement_ids: [], history: [] };
    let failUpload = true;
    const publishKeys = [];
    const errors = [];
    const page = await context.newPage();
    page.setDefaultNavigationTimeout(60000);
    page.on('pageerror', error => errors.push(error.message));
    await context.route('**/api/v1/**', async route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      let data = form;
      let error = null;
      if (path.endsWith('/me/kyc')) data = record;
      else if (path.endsWith('/terms')) data = { form_version_id: form.id, agreement_ids: [], accepted_agreement_ids: [], retention_policy: form.retention_policy };
      else if (path.endsWith('/documents') && request.method() === 'POST') {
        await new Promise(resolve => setTimeout(resolve, 350));
        if (failUpload) error = { code: 'validation_error', message: 'Invalid PDF document.' };
        else data = { id: 'doc-1', filename: 'synthetic-pan.pdf', field_key: 'pan', content_type: 'application/pdf', review_status: 'pending', version: 1, file_size_bytes: 20 };
      } else if (path.endsWith('/configuration') && request.method() === 'POST') {
        const payload = request.postDataJSON();
        publishKeys.push(payload.request_key);
        await new Promise(resolve => setTimeout(resolve, 200));
        form = { ...payload, id: `form-${form.form_version + 1}`, form_version: form.form_version + 1 };
        data = form;
      }
      await route.fulfill({ status: error ? 422 : 200, contentType: 'application/json', body: JSON.stringify({ success: !error, data: error ? null : data, error, meta: null }) });
    });
    await page.goto('http://127.0.0.1:5191/.tmp/partner-kyc-fix/index.html', { waitUntil: 'domcontentloaded' });
    await page.getByLabel('Address', { exact: true }).fill('Retain this address');
    await page.getByLabel(/Private consent/).check();
    const input = page.getByLabel('Upload PAN document');
    const file = { name: 'synthetic-pan.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-synthetic') };
    await input.setInputFiles(file);
    await page.getByText(/synthetic-pan.pdf.*Uploading/).waitFor();
    assert.equal(await page.getByText(/Uploaded for review/).count(), 0);
    await page.getByText('Invalid PDF document.', { exact: true }).waitFor();
    assert.equal(await page.getByLabel('Address', { exact: true }).inputValue(), 'Retain this address');
    await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === 'Upload PAN document');
    failUpload = false;
    await input.setInputFiles(file);
    await page.getByText(/synthetic-pan.pdf.*Uploaded for review/).waitFor();
    assert.equal(await page.getByText('Invalid PDF document.', { exact: true }).count(), 0);
    form = { ...form, id: 'form-2', form_version: 2, fields: [...form.fields, field('custom', 'New requirement', 'text', { required: true })] };
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.getByRole('button', { name: 'Review and Apply Updated Form' }).click();
    await page.getByText('New requirement is required.', { exact: true }).waitFor();
    assert.equal(await page.getByLabel('Address', { exact: true }).inputValue(), 'Retain this address');
    assert.equal(await page.getByText(/synthetic-pan.pdf.*Uploaded: pending/).count(), 1);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await page.goto('http://127.0.0.1:5191/.tmp/partner-kyc-fix/index.html?admin', { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: 'Publish New Form Version' }).click();
    await page.getByText('KYC form version 3 published.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Publish New Form Version' }).click();
    await page.getByText('KYC form version 4 published.', { exact: true }).waitFor();
    assert.equal(publishKeys.length, 2);
    assert.notEqual(publishKeys[0], publishKeys[1]);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(errors, []);
    results.push({ width, uploadStatus: 'passed', fieldErrorAndFocus: 'passed', preservedValuesAndDocuments: 'passed', versionPrompt: 'passed', sequentialPublishKeys: 'passed', layout: 'passed' });
    await context.close();
  }
  console.log(JSON.stringify(results, null, 2));
} finally {
  await browser.close();
  await unlink(`${directory}/main.tsx`);
  await unlink(`${directory}/index.html`);
}
