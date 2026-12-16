import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin=`http://127.0.0.1:${process.env.AFS_SYNC_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_SYNC_API_PORT}`;
const width=Number(process.env.AFS_SYNC_WIDTH);
const apps=JSON.parse(process.env.AFS_SYNC_APPS);
const output='frontend/node_modules/.cache/portal-sync-visibility/browser';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const errors=[];let stage='startup';let checks=0;
async function context() {
  const ctx=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
  await ctx.route('**/*',async route=>{
    const url=new URL(route.request().url());
    if(url.pathname.startsWith('/api/v1/')) return route.fulfill({response:await route.fetch({url:api+url.pathname+url.search})});
    return url.origin===origin ? route.continue() : route.abort();
  });
  ctx.on('page',page=>page.on('pageerror',error=>errors.push(error.message)));
  return ctx;
}
async function login(page,mobile,password,role) {
  await page.goto(origin+'/login');
  if(role) {
    await page.getByRole('button',{name:role,exact:true}).click();
    await page.getByLabel('Mobile number',{exact:true}).fill(mobile);
    await page.getByLabel('Password',{exact:true}).fill(password);
  } else {
    await page.getByLabel('Registered mobile number',{exact:true}).fill(mobile);
    await page.getByLabel('4-digit PIN',{exact:true}).fill('1998');
  }
  await page.getByRole('button',{name:'Log in',exact:true}).click();
  await page.waitForURL(url=>url.pathname!== '/login');
}
async function navigate(page,path) {await page.goto(origin+path);}
async function noOverflow(page) {assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Page-level horizontal overflow');}
async function financialLabels(page,approved,disbursed) {
  // Exact labels avoid confusing status/date labels with financial values.
  assert.equal(await page.getByText('Approved Amount',{exact:true}).count()>0,approved);
  assert.equal(await page.getByText('Disbursed Amount',{exact:true}).count()>0,disbursed);
  await noOverflow(page);
}
try {
  for(let i=0;i<100;i++){try{if((await fetch(origin)).ok)break;}catch{}await new Promise(r=>setTimeout(r,200));}
  const ownerContext=await context();const owner=await ownerContext.newPage();
  stage='owner-login';await login(owner,'9000000001','OwnerPass1!','Employee');
  for(const index of [0,1,3]) {
    const app=apps[index];
    for(const [approved,disbursed] of [[true,true],[true,false],[false,true],[false,false]]) {
      stage=`visibility-${index}-${approved}-${disbursed}`;
      await navigate(owner,`/applications/${app.id}`);
      const section=owner.getByRole('region',{name:'Customer Portal Financial Visibility'});
      const a=section.getByLabel('Show Approved Amount in Customer Portal');
      const d=section.getByLabel('Show Disbursed Amount in Customer Portal');
      await a.setChecked(approved);await d.setChecked(disbursed);
      const saved=owner.waitForResponse(r=>r.url().endsWith('/customer-financial-visibility')&&r.request().method()==='PUT'&&r.status()===200);
      await section.getByRole('button',{name:'Save visibility',exact:true}).click();await saved;
      await owner.reload();await a.waitFor();assert.equal(await a.isChecked(),approved);assert.equal(await d.isChecked(),disbursed);
      await noOverflow(owner);
      const ctx=await context();const customer=await ctx.newPage();
      await login(customer,app.mobile);
      await customer.getByText(app.application_code,{exact:true}).first().waitFor();
      await customer.getByText('Disbursed',{exact:true}).first().waitFor();
      await financialLabels(customer,approved,disbursed);
      await customer.screenshot({path:`${output}/${width}-${index}-${Number(approved)}${Number(disbursed)}.png`,fullPage:true});
      await navigate(customer,'/portal/applications');
      await customer.getByText(app.application_code,{exact:true}).first().waitFor();
      await financialLabels(customer,approved,disbursed);
      await navigate(customer,`/portal/applications/${app.id}`);
      await customer.getByText('Disbursed',{exact:true}).first().waitFor();
      await financialLabels(customer,approved,disbursed);
      await navigate(customer,`/portal/applications/${app.id}/timeline`);
      await customer.getByText('Disbursed',{exact:true}).first().waitFor();await noOverflow(customer);
      await ctx.close();checks++;
    }
  }
  const partnerContext=await context();const partner=await partnerContext.newPage();
  stage='partner-commission';await login(partner,'9700000001','PartnerPass1!','Partner');
  await navigate(partner,'/referral-portal/commissions');
  await partner.getByText('Commission calculation details',{exact:true}).first().click();
  const details=partner.getByRole('region',{name:'Commission Calculation Details'}).first();
  await details.waitFor();await details.getByText('Sync Partner P1',{exact:true}).waitFor();
  assert(!/[a-f0-9]{24}/i.test(await details.innerText()),'Raw Mongo ID in calculation display');
  await noOverflow(partner);await partner.screenshot({path:`${output}/${width}-commission.png`,fullPage:true});
  await partnerContext.close();await ownerContext.close();
  assert.deepEqual(errors,[]);
  const result={width,visibility_checks:checks,owner_persistence:true,customer_surfaces:true,readable_commission:true,page_errors:errors};
  await writeFile(`${output}/${width}-result.json`,JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
} catch(error) {console.error(JSON.stringify({stage,error:error.message,stack:error.stack}));process.exitCode=1;}
finally {await browser.close();}
