import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const world = JSON.parse(process.env.AFS_QR_REGISTRATION_WORLD);
const origin = `http://127.0.0.1:${process.env.AFS_QR_UI_PORT}`;
const api = `http://127.0.0.1:${process.env.AFS_QR_API_PORT}`;
const out = 'frontend/node_modules/.cache/common-qr-validation/registration';
await mkdir(out, {recursive: true});
const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const context = await browser.newContext({viewport:{width:390,height:1000}});
let page, stage = 'start';
const errors = [];
async function route(route) {
  const url = new URL(route.request().url());
  if(url.pathname.startsWith('/api/v1/')) return route.fulfill({response:await route.fetch({url:api+url.pathname+url.search})});
  if(url.hostname.includes('afs-crm-test-bucket') && ['PUT','OPTIONS'].includes(route.request().method())) return route.fulfill({status:200,headers:{'Access-Control-Allow-Origin':'*','Access-Control-Allow-Methods':'PUT, OPTIONS','Access-Control-Allow-Headers':'*'},body:''});
  return url.origin===origin ? route.continue() : route.abort();
}
await context.route('**/*',route);
const staff = await browser.newContext({viewport:{width:1366,height:1000}});
await staff.route('**/*',route);
await staff.addInitScript(token=>{if(!localStorage.getItem('afs_refresh_token'))localStorage.setItem('afs_refresh_token',token);},world.owner_refresh);
const staffPage=await staff.newPage();
async function checkSource(label) {
  await staffPage.goto(origin+'/leads/document-collection');
  const row=staffPage.locator('tr[data-customer-group]').filter({hasText:world.mobile});
  await row.waitFor();
  await row.getByText('QR Customer',{exact:true}).first().waitFor();
  await staffPage.screenshot({path:`${out}/${label}-collection.png`,fullPage:true});
}
try {
  page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  stage='scan-new-customer';await page.goto(world.qr_url);
  await page.waitForURL(url=>url.pathname==='/login');
  await page.getByRole('link',{name:'Create New Account',exact:true}).click();
  await page.getByLabel('Mobile Number',{exact:true}).fill(world.mobile);
  await page.getByLabel('Create 4-Digit PIN',{exact:true}).fill('0472');
  await page.getByLabel('Confirm 4-Digit PIN',{exact:true}).fill('0472');
  await page.getByRole('button',{name:'Send OTP',exact:true}).click();
  await page.getByLabel('4-digit SMS OTP',{exact:true}).fill('8621');
  await page.getByRole('button',{name:'Verify OTP',exact:true}).click();
  await page.waitForURL('**/portal/applications/new');
  await checkSource('registered');
  stage='product-and-profile';
  await page.getByRole('button',{name:/Personal Loan/}).click();
  await page.waitForURL(/\/portal\/applications\/[a-f0-9]{24}$/);
  const applicationId=page.url().split('/').at(-1);
  await page.getByLabel('Full Name',{exact:true}).fill('Dummy QR Browser Applicant');
  await page.getByLabel(/^Loan Amount/).fill('50000');
  await page.getByRole('button',{name:'Save and continue later',exact:true}).click();
  await page.waitForURL('**/portal/applications');
  await checkSource('draft');
  await page.goto(origin+'/portal/applications/'+applicationId);
  await page.getByLabel('Full Name',{exact:true}).waitFor();
  assert.equal(await page.getByLabel('Full Name',{exact:true}).inputValue(),'Dummy QR Browser Applicant');
  await page.getByRole('button',{name:'Continue',exact:true}).click();
  stage='document-upload';
  await page.locator('input[type=file]').first().setInputFiles({name:'dummy-pan.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==','base64')});
  await page.getByText('Pending Review',{exact:true}).first().waitFor();
  await page.getByRole('button',{name:'Continue',exact:true}).click();
  await page.getByRole('button',{name:'Submit Application',exact:true}).click();
  await page.getByRole('button',{name:'Confirm submission',exact:true}).click();
  await page.waitForURL('**/portal/applications');
  await checkSource('submitted');
  stage='existing-customer-new-scan';
  await page.goto(world.qr_url);
  await page.waitForURL('**/portal/applications/new');
  await page.getByRole('button',{name:/Personal Loan/}).click();
  await page.waitForURL(/\/portal\/applications\/[a-f0-9]{24}$/);
  assert.notEqual(page.url().split('/').at(-1),applicationId);
  await page.getByLabel(/^Loan Amount/).fill('75000');
  assert.equal(await page.getByLabel('Full Name',{exact:true}).count(),0);
  await page.getByRole('button',{name:'Save and continue later',exact:true}).click();
  await page.waitForURL('**/portal/applications');
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({new_customer_otp:true,draft_resume:true,document_upload:true,submission:true,existing_customer_new_draft:true,collection_source:true}));
} catch(e) {
  if(page) {await page.screenshot({path:`${out}/failure.png`,fullPage:true}).catch(()=>{});await writeFile(`${out}/failure.txt`,await page.locator('body').innerText().catch(()=>''));}
  throw new Error(`${stage}: ${e.stack||e}`);
} finally {await browser.close();}
