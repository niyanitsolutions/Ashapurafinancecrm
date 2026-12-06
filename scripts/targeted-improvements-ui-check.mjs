import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const fixture=JSON.parse(process.env.AFS_TARGETED_FIXTURE);
const origin='http://127.0.0.1:5179';
const output='.tmp/targeted-ui';await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results=[];let activePage;const failures=[];
try {
 for (const [index,width] of [1366,768,390].entries()) {
  const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
  await context.route('**/api/v1/**',async route=>{const url=new URL(route.request().url());const response=await route.fetch({url:'http://127.0.0.1:18780'+url.pathname+url.search});await route.fulfill({response});});
  await context.route('https://**',route=>route.abort());
  const page=await context.newPage();activePage=page;page.on("response",r=>{if(r.status()>=400&&r.url().includes("/api/v1/"))failures.push({url:r.url(),status:r.status()});});const errors=[];page.on('pageerror',error=>errors.push(String(error)));
  await page.goto(origin+'/login');await page.getByRole('tab',{name:'Employee / Partner',exact:true}).click();
  await page.locator('#internal-mobile').fill('9000080000');await page.locator('#internal-password').fill('InitialPass1!');await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL('**/dashboard');
  await page.locator('a[href^="/daily-operations"]').first().evaluate(element=>element.click());
  await page.getByRole("button",{name:"Edit",exact:true}).first().click();
  const dialog=page.getByRole('dialog');await dialog.getByLabel('Follow-up status',{exact:true}).waitFor();
  if(index===0) {
   await dialog.getByLabel('Bank / NBFC',{exact:true}).click();
   await dialog.getByRole('checkbox').first().check();
   await dialog.getByLabel('Follow-up status',{exact:true}).selectOption('DISBURSE');
   await dialog.getByLabel('Approved Bank Name',{exact:true}).selectOption({index:1});
   await dialog.getByLabel('Approved Amount',{exact:true}).fill('500000');
   await dialog.getByLabel('Disbursed Amount',{exact:true}).fill('450000');
   await dialog.getByLabel('Disbursement Date',{exact:true}).fill('01/01/2026');
   await dialog.getByLabel('Enable Top-up',{exact:true}).selectOption('true');
   await dialog.getByLabel('Next Eligibility',{exact:true}).selectOption('6');
   await dialog.getByText('Next Eligibility Date: 2026-07-01',{exact:true}).waitFor();
  } else {
   assert.equal(await dialog.getByLabel('Approved Amount',{exact:true}).inputValue(),'500000');
   assert.equal(await dialog.getByLabel('Disbursed Amount',{exact:true}).inputValue(),'450000');
  }
  await dialog.getByLabel("Disbursed Amount",{exact:true}).scrollIntoViewIfNeeded();
  await page.screenshot({path:`${output}/disbursement-form-${width}.png`,fullPage:true,animations:"disabled"});
  await dialog.getByRole('button',{name:'Save changes',exact:true}).click();await page.getByText('Record saved.',{exact:true}).waitFor();
  for(const label of ['Disburse','Top-up']) {
   const workflow=label === 'Disburse' ? 'disburse' : 'topup';
   const pending=page.waitForResponse(response=>{const url=new URL(response.url());return url.pathname.endsWith('/daily-operations/follow-ups')&&url.searchParams.get('workflow')===workflow&&response.status()===200;});
   await page.getByRole('button',{name:label,exact:true}).click();
   const response=await pending;const data=(await response.json()).data;assert.equal(data.total,1);assert.equal(data.items[0].disbursed_amount,450000);
   await page.getByText('Loading records…',{exact:true}).waitFor({state:'hidden'});
   await page.getByRole('columnheader',{name:'Approved Bank Name',exact:true}).waitFor();await page.getByRole('cell',{name:'Synthetic Customer',exact:false}).waitFor();
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   await page.screenshot({path:`${output}/${label.toLowerCase()}-${width}.png`,fullPage:true,animations:"disabled"});
  }
  assert.deepEqual(errors,[]);results.push({width,result:'passed',checks:['linked disbursement save/readback','six-month eligibility','Disburse list','eligible Top-up list','no page overflow','no browser errors']});
  await context.unrouteAll({behavior:'ignoreErrors'});await context.close();
 }
 await writeFile(output+'/results.json',JSON.stringify(results,null,2));console.log(JSON.stringify(results));
} catch(error) { if(activePage){await activePage.screenshot({path:output+"/failure.png",fullPage:true}).catch(()=>{});console.error(JSON.stringify({url:activePage.url(),text:(await activePage.locator("body").innerText()).slice(-3000),failures}));} throw error; } finally {await browser.close();}
