import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { resolve } from 'node:path';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin = 'http://127.0.0.1:43873';
const out = 'frontend/node_modules/.cache/whatsapp-validation';
await mkdir(out, { recursive: true });
const preview = spawn(resolve('frontend/node_modules/.cache/voice-node22/node.exe'), [resolve('frontend/node_modules/vite/bin/vite.js'), 'preview', '--host', '127.0.0.1', '--port', '43873', '--strictPort'], { cwd: resolve('frontend'), windowsHide: true, stdio: 'ignore' });
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
const routes = ['/leads', '/leads/my', '/leads/document-collection', '/leads/transferred', '/daily-operations/follow-ups', '/daily-operations/transferred', '/daily-operations/follow-ups?workflow=reeligible', '/daily-operations/follow-ups?workflow=disburse', '/daily-operations/follow-ups?workflow=topup', '/daily-operations/rejected'];
const numbers = ['9000000101', '9000000202', null];
const id = i => String(i + 1).padStart(24, '0');
const contacts = numbers.map((mobile, i) => ({ id: id(i), full_name: `Dummy Customer ${i}`, customer_name: `Dummy Customer ${i}`, mobile, customer_number: mobile, employee_mobile: '9999999999', lead_code: `DUMMY-${i}`, status: 'new', created_at: '2026-12-22T00:00:00Z', date: '2026-12-22' }));
const results = [];
try {
  for (let i = 0; i < 100; i++) { try { if ((await fetch(origin)).ok) break; } catch {} await new Promise(done => setTimeout(done, 100)); }
  for (const width of [1440, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
    await context.addInitScript(() => localStorage.setItem('afs_refresh_token', 'dummy-local-test'));
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (['wa.me', 'web.whatsapp.com'].includes(url.hostname)) return route.fulfill({ contentType: 'text/html', body: '<h1>Controlled WhatsApp destination fixture</h1>' });
      if (!url.pathname.startsWith('/api/v1/')) return url.origin === origin ? route.continue() : route.abort();
      const path = url.pathname.slice('/api/v1'.length);
      let data = [];
      let meta;
      if (path === '/auth/refresh') data = { access_token: 'dummy-access', refresh_token: 'dummy-local-test', expires_in: 900 };
      else if (path === '/auth/profile') data = { user_id: id(30), role: 'employee', mobile: '9000000000', name: 'Dummy Employee', must_change_password: false, status: 'active', is_mobile_verified: true };
      else if (path === '/my-permissions') data = { grants: Object.fromEntries(['leads:leads', 'daily_operations:follow-ups', 'customer:customers', 'loan_management:applications'].map(key => [key, ['view', 'edit', 'create', 'export']] )) };
      else if (path === '/dashboard/nav') data = ['leads', 'daily_update', 'daily_operations'].map((key, order) => ({ key, label: key, route: key === 'leads' ? '/leads' : '/daily-operations/follow-ups', order }));
      else if (path.endsWith('/identity')) data = { can_transfer: false, employee_id: null };
      else if (path.endsWith('/follow-up-counts')) data = { normal: 3, reeligible: 3, transferred: 3, disburse: 3, topup: 3, rejected: 3 };
      else if (path.endsWith('/counts')) data = { fresh: 3, my_leads: 3, document_collection: 3, assigned: 3, rejected: 0 };
      else if (path.endsWith('/lookups')) data = { self_id: id(30), self_name: 'Dummy Employee', employees: [], leads: [], cases: [] };
      else if (path.includes('/hr-profile')) data = { onboarding: { status: 'verified' } };
      else if (path === '/leads') {
        const search = url.searchParams.get('search');
        const secondPage = url.searchParams.get('page') === '2';
        data = secondPage ? [{ ...contacts[0], id: id(10), full_name: 'Page Two Customer', mobile: '9000000303' }] : contacts.filter(row => !search || row.full_name.includes(search));
        meta = { pagination: { total: search ? data.length : 13, page: secondPage ? 2 : 1, page_size: 10, total_pages: search ? 1 : 2 } };
      } else if (path === '/leads/document-collection/filter-options') data = {};
      else if (path === '/leads/document-collection/grouped') data = { items: contacts.map((row, i) => ({ id: `c${i}`, name: row.full_name, mobile: row.mobile, application_count: 1, primary: { ...row, id: `a${i}`, application_code: `APP-${i}`, product_name: 'Personal Loan', status: 'draft' } })), total: contacts.length };
      else if (path === '/leads/employee-transfers') data = { items: contacts.map((row, i) => ({ id: `t${i}`, record_id: row.id, customer_name: row.full_name, entity: 'daily', direction: 'Incoming', status: 'pending', can_update: true, can_transfer: false, created_at: row.created_at, daily: { customer_number: row.mobile, date: row.date } })), total: contacts.length };
      else if (path === '/daily-operations/follow-ups') data = { items: contacts, total: contacts.length };
      else if (path.includes('notifications')) data = { items: [], total: 0, unread_count: 0 };
      return route.fulfill({ json: { success: true, data, ...(meta ? { meta } : {}) } });
    });
    const manual = await context.newPage();
    await manual.goto('https://web.whatsapp.com/');
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    for (let section = 0; section < routes.length; section++) {
      await page.goto(origin + routes[section]);
      // Each section starts an independent managed-tab scenario. The previous
      // scenario deliberately closed its tab; production retains this guard.
      await page.evaluate(() => sessionStorage.removeItem('afs-whatsapp-managed-attempt'));
      const links = page.getByRole('link', { name: 'WhatsApp', exact: true });
      await links.first().waitFor();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'Table actions must not overflow the page viewport');
      assert.equal(await links.count(), 2);
      assert.equal(await page.getByRole('button', { name: /WhatsApp unavailable/ }).count(), 1);
      for (let i = 0; i < 2; i++) assert.equal(await links.nth(i).getAttribute('href'), `https://wa.me/91${numbers[i]}`);
      const event = page.waitForEvent('popup');
      await links.first().click();
      const chat = await event;
      await chat.waitForURL(`https://wa.me/91${numbers[0]}`);
      assert.equal(await chat.evaluate(() => { try { void window.opener.document; return false; } catch { return true; } }), true, 'Cross-origin CRM document must remain inaccessible');
      assert.equal(manual.url(), 'https://web.whatsapp.com/');
      const count = context.pages().length;
      await page.bringToFront();
      await links.nth(1).click();
      await chat.waitForURL(`https://wa.me/91${numbers[1]}`);
      assert.equal(context.pages().length, count, 'Repeated customer clicks created another target');
      await page.bringToFront();
      await links.first().click();
      await chat.waitForURL(`https://wa.me/91${numbers[0]}`);
      assert.equal(context.pages().length, count);
      await chat.close();
      await page.screenshot({ path: `${out}/${width}-${section}.png`, fullPage: true });
      results.push({ width, section: routes[section], contacts: 2, disabled: 1, reused_target: true });
    }
    // Existing filters, empty states, pagination, refresh and tab switching keep
    // deriving the destination from the current row, not a stale closure.
    await page.goto(origin + '/leads');
    const search = page.getByPlaceholder(/Search by name, code, mobile, email/);
    await search.fill('Dummy Customer 1');
    await page.waitForFunction(() => document.querySelectorAll('a[aria-label="WhatsApp"]').length === 1);
    assert.equal(await page.getByRole('link', { name: 'WhatsApp', exact: true }).getAttribute('href'), `https://wa.me/91${numbers[1]}`);
    await search.fill('no-match');
    await page.waitForFunction(() => document.querySelectorAll('a[aria-label="WhatsApp"]').length === 0);
    await search.fill('');
    await page.getByRole('link', { name: 'WhatsApp', exact: true }).nth(1).waitFor();
    await page.getByRole('button', { name: 'Next page', exact: true }).click();
    await page.getByText('Page Two Customer', { exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: 'WhatsApp', exact: true }).getAttribute('href'), 'https://wa.me/919000000303');
    await page.reload();
    await page.getByRole('link', { name: 'WhatsApp', exact: true }).nth(1).waitFor();
    await page.getByRole('link', { name: /^My Leads/ }).click();
    await page.waitForURL(url => url.pathname === '/leads/my');
    await page.getByRole('link', { name: 'WhatsApp', exact: true }).nth(1).waitFor();
    // Explicit popup denial: the actual anchor takes the current tab to HTTPS.
    await page.goto(origin + '/leads');
    await page.getByRole('link', { name: 'WhatsApp', exact: true }).first().waitFor();
    await page.evaluate(() => { sessionStorage.removeItem('afs-whatsapp-managed-attempt'); window.open = () => null; });
    await page.getByRole('link', { name: 'WhatsApp', exact: true }).first().click();
    await page.waitForURL(`https://wa.me/91${numbers[0]}`);
    await page.goBack();
    await page.getByRole('link', { name: 'WhatsApp', exact: true }).first().waitFor();
    assert.deepEqual(errors, []);
    await context.close();
  }
  await writeFile(`${out}/results.json`, JSON.stringify(results, null, 2));
  console.log(JSON.stringify({ scenarios: results.length, target_reuse: true, manual_tab_preserved: true, popup_fallback: true, physical_app_handoff: 'not tested' }));
} finally { await browser.close(); preview.kill(); }
