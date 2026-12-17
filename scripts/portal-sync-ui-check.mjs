import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin=`http://127.0.0.1:${process.env.AFS_SYNC_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_SYNC_API_PORT}`;
const width=Number(process.env.AFS_SYNC_WIDTH);
const apps=JSON.parse(process.env.AFS_SYNC_APPS);
const output='frontend/node_modules/.cache/global-financial-visibility/browser';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const errors=[];let stage='startup';let checks=0;let existingLogoOverflow=false;
async function context() {
  const ctx=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
  await ctx.route('**/*',async route=>{
    const url=new URL(route.request().url());
    try {
      if(url.pathname.startsWith('/api/v1/')) return await route.fulfill({response:await route.fetch({url:api+url.pathname+url.search})});
      return url.origin===origin ? await route.continue() : await route.abort();
    } catch(error) {
      if(/disposed|closed|aborted/i.test(error.message))return;
      throw new Error(`Local browser proxy failed for ${url.pathname}`);
    }
  });
  ctx.on('page',page=>page.on('pageerror',error=>errors.push(error.message)));
  return ctx;
}
async function closeContext(ctx){await ctx.unrouteAll({behavior:'ignoreErrors'});await ctx.close();}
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
async function noOverflow(page) {
  const dimensions=await page.evaluate(()=>({viewport:innerWidth,width:document.documentElement.scrollWidth,offenders:Array.from(document.querySelectorAll('*')).filter(node=>{const box=node.getBoundingClientRect();return box.right>innerWidth+2&&box.width>0;}).slice(0,12).map(node=>({tag:node.tagName,text:node.textContent.trim(),class:node.className,width:Math.round(node.getBoundingClientRect().width)}))}));
  if(dimensions.width>dimensions.viewport+2)await page.screenshot({path:`${output}/${width}-overflow.png`,fullPage:true});
  if(page.url().endsWith('/settings/company') && dimensions.width>dimensions.viewport+2) {
    // Confirmed unchanged HEAD issue in the separate existing Logo upload row.
    // The assignment forbids modifying unrelated Settings sections.
    assert(dimensions.offenders.length===1 && dimensions.offenders[0].tag==='BUTTON' && dimensions.offenders[0].text==='Upload',JSON.stringify(dimensions));
    const settings=page.getByRole('region',{name:'Financial Visibility Settings',exact:true});
    assert(await settings.evaluate(node=>Array.from(node.querySelectorAll('*')).every(child=>child.getBoundingClientRect().right<=innerWidth+2)),'New financial settings overflow');
    existingLogoOverflow=true;
  } else assert(dimensions.width<=dimensions.viewport+2,JSON.stringify(dimensions));
}
async function financialLabels(page,approved,disbursed) {
  await page.waitForFunction(({approved,disbursed})=>{
    const labels=Array.from(document.querySelectorAll('dt')).map(node=>node.textContent);
    return labels.includes('Approved Amount')===approved && labels.includes('Disbursed Amount')===disbursed;
  },{approved,disbursed},{timeout:6000});
  assert.equal(await page.locator('dt').filter({hasText:/^Approved Amount$/}).count()>0,approved);
  assert.equal(await page.locator('dt').filter({hasText:/^Disbursed Amount$/}).count()>0,disbursed);
  await noOverflow(page);
}
try {
  for(let i=0;i<100;i++){try{if((await fetch(origin)).ok)break;}catch{}await new Promise(r=>setTimeout(r,200));}
  const ownerContext=await context();const owner=await ownerContext.newPage();
  stage='owner-login';await login(owner,'9000000001','OwnerPass1!','Employee');
  await navigate(owner,'/settings/company');
  const settings=owner.getByRole('region',{name:'Financial Visibility Settings',exact:true});
  const customerSettings=settings.getByRole('region',{name:'Customer Portal Financial Visibility',exact:true});
  const partnerSettings=settings.getByRole('region',{name:'Partner Portal Financial Visibility',exact:true});
  async function global(kind,approved,disbursed) {
    const section=kind==='customer'?customerSettings:partnerSettings;
    await section.getByLabel(`Show Approved Amount to all ${kind}s.`,{exact:true}).setChecked(approved);
    await section.getByLabel(`Show Disbursed Amount to all ${kind}s.`,{exact:true}).setChecked(disbursed);
  }
  async function save() {
    const saved=owner.waitForResponse(r=>r.url().endsWith('/company-settings/financial-visibility')&&r.request().method()==='PUT'&&r.status()===200);
    await settings.getByRole('button',{name:'Save financial visibility',exact:true}).click();await saved;
    await settings.getByText('Financial visibility settings saved.',{exact:true}).waitFor();
  }
  async function choose(section,kind,name) {
    await section.getByLabel(`Allow selected ${kind}s to see both Approved Amount and Disbursed Amount.`,{exact:true}).setChecked(true);
    const search=section.getByRole('combobox');await search.fill(name);
    await section.getByRole('option',{name:new RegExp(name)}).click();
    await section.getByRole('button',{name:`Close ${kind} results`,exact:true}).click();
  }
  for(const [approved,disbursed] of [[false,true],[true,true],[true,false],[false,false]]) {
    stage=`global-${approved}-${disbursed}`;
    await global('customer',approved,disbursed);await global('partner',!approved,!disbursed);await save();
    await owner.reload();await customerSettings.getByLabel('Show Approved Amount to all customers.').waitFor();
    assert.equal(await customerSettings.getByLabel('Show Approved Amount to all customers.').isChecked(),approved);
    assert.equal(await partnerSettings.getByLabel('Show Approved Amount to all partners.').isChecked(),!approved);
    await noOverflow(owner);
    for(const index of [0,2,4,6]) {
      const app=apps[index];const ctx=await context();const customer=await ctx.newPage();
      await login(customer,app.mobile);
      await customer.getByText(app.application_code,{exact:true}).first().waitFor();
      await customer.getByText('Disbursed',{exact:true}).first().waitFor();
      await financialLabels(customer,approved,disbursed);
      await customer.screenshot({path:`${output}/${width}-${index}-${Number(approved)}${Number(disbursed)}.png`,fullPage:true});
      await navigate(customer,'/portal/applications');await customer.getByText(app.application_code,{exact:true}).first().waitFor();
      await financialLabels(customer,approved,disbursed);
      await navigate(customer,`/portal/applications/${app.id}`);await customer.getByText('Disbursed',{exact:true}).first().waitFor();await financialLabels(customer,approved,disbursed);
      await navigate(customer,`/portal/applications/${app.id}/timeline`);await customer.getByText('Disbursed',{exact:true}).first().waitFor();await noOverflow(customer);
      await closeContext(ctx);checks++;
    }
    const pctx=await context();const partner=await pctx.newPage();
    await login(partner,'9700000001','PartnerPass1!','Partner');await navigate(partner,'/referral-portal/commissions');
    await partner.getByText('Commission calculation details',{exact:true}).first().click();
    const details=partner.getByRole('region',{name:'Commission Calculation Details'}).first();
    await details.waitFor();await details.getByText('Global Partner A',{exact:true}).waitFor();
    await financialLabels(partner,!approved,!disbursed);
    assert(!/[a-f0-9]{24}/i.test(await details.innerText()),'Raw Mongo ID in calculation display');
    await noOverflow(partner);await partner.screenshot({path:`${output}/${width}-commission-${Number(approved)}${Number(disbursed)}.png`,fullPage:true});await closeContext(pctx);
  }
  stage='selected-exceptions';
  await global('customer',false,true);await global('partner',false,true);
  await choose(customerSettings,'customer','Global Customer A');await choose(customerSettings,'customer','Global Customer B');
  await choose(partnerSettings,'partner','Global Partner A');await save();await owner.reload();
  await customerSettings.getByRole('button',{name:'Remove Global Customer A',exact:true}).waitFor();
  await customerSettings.getByRole('button',{name:'Remove Global Customer B',exact:true}).waitFor();
  await noOverflow(owner);await owner.screenshot({path:`${output}/${width}-settings.png`,fullPage:true});
  const active=[];
  for(const [kind,mobile] of [['customer',apps[0].mobile],['customer',apps[2].mobile],['partner','9700000001'],['partner','9700099201']]) {
    const ctx=await context();const page=await ctx.newPage();await login(page,mobile,kind==='partner'?'PartnerPass1!':undefined,kind==='partner'?'Partner':undefined);
    if(kind==='partner'){await navigate(page,'/referral-portal/commissions');await page.getByText('Commission calculation details',{exact:true}).first().click();}
    await page.locator('dt').filter({hasText:/^Disbursed Amount$/}).first().waitFor();
    const visible=kind==='customer'||mobile==='9700000001';await financialLabels(page,visible,true);
    active.push({ctx,page,kind});
  }
  await choose(partnerSettings,'partner','Global Partner B');await save();
  await customerSettings.getByRole('button',{name:'Remove Global Customer A',exact:true}).click();
  await partnerSettings.getByRole('button',{name:'Remove Global Partner A',exact:true}).click();await save();
  stage='active-session-revocation';
  for(const item of active) {
    const allowed=item===active[1]||item===active[3];
    await item.page.bringToFront();
    if(!allowed)await item.page.locator('dt').filter({hasText:/^Approved Amount$/}).first().waitFor({state:'hidden',timeout:6000});
    else await item.page.locator('dt').filter({hasText:/^Approved Amount$/}).first().waitFor({timeout:6000});
    await financialLabels(item.page,allowed,true);
  }
  for(const [section,kind] of [[customerSettings,'customer'],[partnerSettings,'partner']])await section.getByLabel(`Allow selected ${kind}s to see both Approved Amount and Disbursed Amount.`).setChecked(false);
  await save();await owner.reload();
  await customerSettings.getByRole('button',{name:'Remove Global Customer B',exact:true}).waitFor();
  await partnerSettings.getByRole('button',{name:'Remove Global Partner B',exact:true}).waitFor();
  for(const item of active) {await item.page.bringToFront();await item.page.locator('dt').filter({hasText:/^Approved Amount$/}).first().waitFor({state:'hidden',timeout:6000});}
  for(const [section,kind] of [[customerSettings,'customer'],[partnerSettings,'partner']])await section.getByLabel(`Allow selected ${kind}s to see both Approved Amount and Disbursed Amount.`).setChecked(true);
  await save();
  for(const item of [active[1],active[3]]) {await item.page.bringToFront();await item.page.locator('dt').filter({hasText:/^Approved Amount$/}).first().waitFor({timeout:6000});}
  for(const item of active)await closeContext(item.ctx);
  // Restore defaults for the next independent viewport journey, explicitly in UI.
  for(const [section,kind] of [[customerSettings,'customer'],[partnerSettings,'partner']])await section.getByLabel(`Allow selected ${kind}s to see both Approved Amount and Disbursed Amount.`).setChecked(false);
  while(await settings.getByRole('button',{name:/^Remove /}).count())await settings.getByRole('button',{name:/^Remove /}).first().click();
  await save();await closeContext(ownerContext);
  assert.deepEqual(errors,[]);
  const result={width,visibility_checks:checks,owner_persistence:true,customer_surfaces:true,readable_commission:true,selected_exceptions:true,active_revocation:true,preexisting_company_logo_overflow:existingLogoOverflow,page_errors:errors};
  await writeFile(`${output}/${width}-result.json`,JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
} catch(error) {console.error(JSON.stringify({stage,error:error.message,stack:error.stack}));process.exitCode=1;}
finally {for(const ctx of browser.contexts())await closeContext(ctx);await browser.close();}
