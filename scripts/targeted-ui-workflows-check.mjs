import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin = `http://127.0.0.1:${process.env.AFS_SYNC_UI_PORT}`;
const api = `http://127.0.0.1:${process.env.AFS_SYNC_API_PORT}`;
const width = Number(process.env.AFS_SYNC_WIDTH);
const apps = JSON.parse(process.env.AFS_SYNC_APPS);
const output = 'frontend/node_modules/.cache/targeted-ui/browser';
await mkdir(output, {recursive:true});
const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const context = await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
const errors = [], failures = [];
let page, stage = 'login';
async function screenshot(name) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2), 'Page overflow');
  await page.screenshot({path:`${output}/${width}-${name}.png`,fullPage:true});
}
try {
  await context.route('**/*',async route => {
    const url = new URL(route.request().url());
    if(url.pathname.startsWith('/api/v1/')) {
      const response = await route.fetch({url:api + url.pathname + url.search});
      if(response.status() >= 500) failures.push({path:url.pathname,status:response.status()});
      return route.fulfill({response});
    }
    return url.origin === origin ? route.continue() : route.abort();
  });
  page = await context.newPage();
  page.on('pageerror',error => errors.push(error.message));
  await page.goto(origin+'/login');
  await page.getByRole('button',{name:'Employee',exact:true}).click();
  await page.getByLabel('Mobile number',{exact:true}).fill('9000000001');
  await page.getByLabel('Password',{exact:true}).fill('OwnerPass1!');
  await page.getByRole('button',{name:'Log in',exact:true}).click();
  await page.waitForURL(url => url.pathname !== '/login');

  stage = 'document-collection';
  await page.goto(origin+'/leads/document-collection');
  const expand = page.getByRole('button',{name:'Expand',exact:true}).first();
  await expand.click();
  await page.getByRole('link',{name:'TARGETED-DRAFT-0',exact:true}).waitFor();
  assert.equal(await page.getByRole('link',{name:/TARGETED-DRAFT-/}).count(),6);
  await screenshot(stage);
  await page.getByRole('button',{name:'Collapse',exact:true}).first().click();
  assert.equal(await page.getByRole('link',{name:'TARGETED-DRAFT-0',exact:true}).isVisible(),false);

  stage = 'daily-follow-up';
  await page.goto(origin+'/daily-operations/follow-ups?search='+encodeURIComponent(apps[0].mobile));
  const details = page.getByRole('button',{name:'History',exact:true}).first();
  assert.equal(await page.getByRole('button',{name:'Details',exact:true}).count(),0);
  await details.waitFor();
  assert.equal(await page.getByRole('columnheader',{name:'REMARKS DATE',exact:true}).count(),0);
  assert.equal(await page.getByRole('columnheader',{name:'FOLLOW PENDING',exact:true}).count(),0);
  await screenshot(stage);
  await details.click();
  await page.getByRole('dialog',{name:'Record history'}).waitFor();
  await page.getByRole('button',{name:'View application',exact:true}).first().waitFor();
  await screenshot('daily-history');

  stage = 'partner-view';
  await page.goto(origin+'/referral-partners');
  await page.getByRole('button',{name:'View',exact:true}).first().click();
  const partner = page.getByRole('dialog',{name:'Partner details',exact:true});
  await partner.getByRole('heading',{name:'Referral configuration',exact:true}).waitFor();
  await partner.getByRole('heading',{name:'Commission summary and payment history',exact:true}).waitFor();
  await page.waitForLoadState('networkidle');
  assert.equal(await partner.getByRole('alert').count(),0);
  await screenshot(stage);

  stage = 'commission-rules';
  await page.goto(origin+'/commission-rules');
  await page.getByRole('button',{name:'View',exact:true}).first().waitFor();
  assert.equal(await page.getByRole('button',{name:'Create Rule Version',exact:true}).count(),0);
  await screenshot(stage);
  await page.getByRole('button',{name:'View',exact:true}).first().click();
  await page.getByRole('dialog',{name:'Partner commission configurations and history'}).getByRole('columnheader',{name:'Version',exact:true}).waitFor();
  await screenshot('commission-details');
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Historic Management',exact:true}).click();
  stage = 'historic-management';
  await page.getByRole('columnheader',{name:'Effective dates',exact:true}).waitFor();
  await page.getByText('View / History',{exact:true}).first().click();
  await page.getByRole('button',{name:'Create prospective replacement',exact:true}).first().waitFor();
  await screenshot(stage);
  assert.deepEqual(errors,[]);
  assert.deepEqual(failures,[]);
  const result = {width,pages_loaded:5,page_errors:errors,server_errors:failures};
  await writeFile(`${output}/${width}-result.json`,JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
} catch(error) {
  if(page) await page.screenshot({path:`${output}/${width}-failure.png`,fullPage:true});
  console.error(JSON.stringify({stage,error:error.message}));
  process.exitCode = 1;
} finally {
  await context.unrouteAll({behavior:'ignoreErrors'});
  await context.close();
  await browser.close();
}
