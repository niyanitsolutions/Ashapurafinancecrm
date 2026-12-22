import { createServer } from 'node:http';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const out = 'frontend/node_modules/.cache/whatsapp-tab-fix';
await mkdir(out, { recursive: true });
const source = await readFile(process.env.AFS_WA_SOURCE || 'frontend/src/shared/whatsapp.ts', 'utf8');
const navigation = source.slice(source.indexOf('export const WHATSAPP_TARGET')).replaceAll('export ', '').replace(': Window | null', '').replace('(url: string): boolean', '(url)');
const server = createServer((request, response) => {
  if (request.url.startsWith('/isolated')) {
    response.setHeader('Cross-Origin-Opener-Policy', 'same-origin');
    response.end('<h1>Local COOP isolation test destination</h1>');
  } else {
    response.setHeader('Content-Type', 'text/html');
    response.end(`${['a', 'b', 'c'].map((id, index) => `<a id="${id}" href="https://wa.me/1202555010${index + 1}" onclick="if(openWhatsApp(this.href))event.preventDefault()">${id}</a>`).join(' ')}<script>${navigation}</script>`);
  }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
const results = [];
try {
  for (const mode of ['coop', ...(process.env.AFS_WA_REAL === '1' ? ['real'] : [])]) {
    const context = await browser.newContext();
    if (mode === 'coop') await context.route('https://wa.me/**', route => route.fulfill({ status: 302, headers: { location: origin.replace('127.0.0.1', 'localhost') + '/isolated' } }));
    const page = await context.newPage();
    const headers = [];
    const failures = [];
    context.on('requestfailed', request => failures.push({ host: new URL(request.url()).host, error: request.failure()?.errorText }));
    if (mode === 'real') context.on('response', async response => { if (/whatsapp\.com|wa\.me/.test(response.url())) headers.push({ origin: new URL(response.url()).origin, status: response.status(), coop: response.headers()['cross-origin-opener-policy'] || null }); });
    await page.goto(origin);
    for (const customer of ['a', 'b', 'c', 'c']) {
      if (page.url() !== origin + '/') await page.goto(origin);
      await page.bringToFront();
      await page.locator('#' + customer).click();
      await page.waitForTimeout(mode === 'real' ? 8000 : 500);
      const currentTabFallback = !page.url().startsWith(origin);
      results.push({ mode, customer, tabs: context.pages().length, currentTabFallback, handleClosed: currentTabFallback ? null : await page.evaluate(() => chatWindow?.closed ?? null), destinations: context.pages().slice(1).map(p => ({ origin: (() => { try { return new URL(p.url()).origin; } catch { return p.url(); } })(), closed: p.isClosed() })), headers: [...headers], failures: [...failures] });
      if (context.pages().length !== 2) throw new Error(`${mode}/${customer}: unexpected extra tab`);
    }
    await context.close();
  }
  await writeFile(`${out}/final-isolation-results.json`, JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results));
} finally { await browser.close(); await new Promise(resolve => server.close(resolve)); }
