import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { resolve } from 'node:path';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const port = 43871;
const origin = `http://127.0.0.1:${port}`;
const out = 'frontend/node_modules/.cache/login-brand-validation';
await mkdir(out, { recursive: true });
const preview = spawn(resolve('frontend/node_modules/.cache/voice-node22/node.exe'), [resolve('frontend/node_modules/vite/bin/vite.js'), 'preview', '--host', '127.0.0.1', '--port', String(port), '--strictPort'], { cwd: resolve('frontend'), windowsHide: true, stdio: 'ignore' });
preview.on('error', () => {});
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
const results = [];
try {
  let ready = false;
  for (let n = 0; n < 80; n++) {
    try { if ((await fetch(origin)).ok) { ready = true; break; } } catch { /* Starting. */ }
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  assert(ready, 'Local Vite preview did not start');
  for (const [width, height] of [[320,568],[360,640],[390,667],[390,844],[430,803],[768,1024],[1024,768],[1366,650],[1366,768],[1440,900],[1920,909]]) {
    for (const mode of ['customer', 'employee', 'partner']) {
      const context = await browser.newContext({ viewport: { width, height }, reducedMotion: 'reduce' });
      await context.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.pathname.startsWith('/api/v1/')) {
          if (url.pathname.endsWith('/auth/pin/policy')) return route.fulfill({ json: { success: true, data: { mode: 'enrollment' } } });
          if (url.pathname.endsWith('/auth/login') || url.pathname.endsWith('/auth/pin/login')) return route.fulfill({ status: 401, json: { error: { code: 'invalid_credentials', message: 'Dummy credentials rejected' } } });
          return route.fulfill({ status: 401, json: { error: { code: 'unauthorized', message: 'No test session' } } });
        }
        return url.origin === origin ? route.continue() : route.abort();
      });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(origin + '/login' + (mode === 'customer' ? '' : `?mode=${mode}`));
      await page.getByRole('heading', { name: `${mode[0].toUpperCase() + mode.slice(1)} Login` }).waitFor();
      await page.locator('.ashapura-adviser-photo').evaluate(img => img.decode());
      assert.equal(await page.getByText('Unable to load sign-in policy.', { exact: false }).count(), 0);
      assert.equal(await page.title(), 'Ashapura Financial services');
      assert(await page.locator('link[rel="icon"]').getAttribute('href'));
      assert(await page.locator('.ashapura-login-logo').evaluate(img => img.complete && img.naturalWidth > 0));
      assert.equal(await page.getByText('Powered By', { exact: false }).count(), 1);
      assert.equal(await page.getByText('Customer account access', { exact: true }).count(), 0);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `Horizontal overflow: ${mode}/${width}`);
      if (mode === 'customer') {
        assert.equal(await page.getByRole('link', { name: 'Create New Account' }).getAttribute('href'), '/register');
        await page.getByRole('button', { name: 'Existing account migration: password sign-in' }).waitFor();
        const colour = await page.getByRole('link', { name: 'Create New Account' }).evaluate(el => getComputedStyle(el).backgroundColor);
        assert.equal(colour, 'rgb(255, 107, 0)');
        await page.getByLabel('Registered mobile number', { exact: true }).fill('9000000000');
        await page.getByLabel('4-digit PIN', { exact: true }).fill('1234');
        await page.getByRole('button', { name: 'Show PIN', exact: true }).click();
        assert.equal(await page.getByLabel('4-digit PIN', { exact: true }).getAttribute('type'), 'text');
        await page.getByRole('button', { name: 'Hide PIN', exact: true }).click();
      } else {
        await page.getByLabel('Mobile number', { exact: true }).fill('9000000000');
        await page.getByLabel('Password', { exact: true }).fill('DummyPassword1!');
      }
      await page.evaluate(async () => {
        await Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity).map(animation => animation.finished.catch(() => {})));
      });
      const fit = await page.evaluate(() => {
        const shell = document.querySelector('.ashapura-login-shell');
        const card = document.querySelector('.ashapura-login-card');
        const footer = document.querySelector('.ashapura-powered').getBoundingClientRect();
        const cardBox = card.getBoundingClientRect();
        const heading = document.querySelector('.login-welcome');
        const buttons = [...document.querySelectorAll('.ashapura-login-card button, .ashapura-login-card input, .login-register')].filter(el => el.offsetWidth && el.offsetHeight).map(el => el.getBoundingClientRect());
        return { documentHeight: document.documentElement.scrollHeight, viewportHeight: innerHeight,
          shellOverflow: shell.scrollHeight - shell.clientHeight, cardOverflow: card.scrollHeight - card.clientHeight,
          footerBottom: footer.bottom, controlsFit: buttons.every(box => box.top >= 0 && box.bottom <= innerHeight + 1),
          headingAlign: getComputedStyle(heading).textAlign,
          spaceAbove: heading.getBoundingClientRect().top - cardBox.top, spaceBelow: cardBox.bottom - footer.bottom,
          mobileLift: parseFloat(getComputedStyle(shell).gridTemplateRows.split(' ')[2]) || 0,
          cardTop: cardBox.top,
          imageOverlap: document.querySelector('.ashapura-adviser-photo').getBoundingClientRect().bottom - cardBox.top,
          descriptionBottom: document.querySelector('.ashapura-story-description').getBoundingClientRect().bottom,
          trustTop: getComputedStyle(document.querySelector('.ashapura-trust')).display === 'none' ? null : document.querySelector('.ashapura-trust').getBoundingClientRect().top };
      });
      assert(fit.documentHeight <= height + 1 && fit.shellOverflow <= 1 && fit.cardOverflow <= 1 && fit.footerBottom <= height + 1 && fit.controlsFit, `Vertical fit ${mode}/${width}x${height}: ${JSON.stringify(fit)}`);
      assert(fit.trustTop === null || fit.descriptionBottom <= fit.trustTop + 1, `Hero text overlap ${mode}/${width}x${height}: ${JSON.stringify(fit)}`);
      if (width >= 768) assert(fit.headingAlign === 'center' && Math.abs(fit.spaceAbove - fit.spaceBelow) < 26, `Desktop centering ${mode}/${width}x${height}: ${JSON.stringify(fit)}`);
      if (width < 768 && height > 760) assert(fit.mobileLift >= 16, `Mobile card lift ${mode}/${width}x${height}: ${JSON.stringify(fit)}`);
      if (width < 768) assert(fit.trustTop === null && fit.imageOverlap >= 10 && fit.imageOverlap <= 40 && fit.descriptionBottom <= fit.cardTop, `Mobile laptop overlap ${mode}/${width}x${height}: ${JSON.stringify(fit)}`);
      await page.screenshot({ path: `${out}/${width}-${height}-${mode}.png`, fullPage: true });
      assert.deepEqual(errors, []);
      results.push({ width, height, mode, no_overflow: true, assets: true, form_controls: true });
      await context.close();
    }
  }
  await writeFile(`${out}/results.json`, JSON.stringify(results, null, 2));
  console.log(JSON.stringify({ scenarios: results.length, results }));
} finally {
  await browser.close();
  preview.kill();
}
