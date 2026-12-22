import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const world=JSON.parse(process.env.AFS_SCHEMA_WORLD);
const origin=`http://127.0.0.1:${process.env.AFS_SCHEMA_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_SCHEMA_API_PORT}`;
const out='frontend/node_modules/.cache/schema-kyc-validation/browser';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const errors=[];let page,stage='start';
async function context(token,width=1366){
 const ctx=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
 if(token)await ctx.addInitScript(value=>{if(!localStorage.getItem('afs_refresh_token'))localStorage.setItem('afs_refresh_token',value);},token);
 await ctx.route('**/*',async route=>{const u=new URL(route.request().url());if(u.pathname.startsWith('/api/v1/')){try{return await route.fulfill({response:await route.fetch({url:api+u.pathname+u.search})});}catch{return route.abort().catch(()=>{});}}return u.origin===origin?route.continue():route.abort();});
 const p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));return {ctx,p};
}
async function shot(label){assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),`overflow ${label}`);await page.screenshot({path:`${out}/${label}.png`,fullPage:true});}
async function fields(product,all=true){
 if(!product.hidden_upi){const upi=page.getByLabel(/^UPI ID/);await upi.waitFor();assert.equal(await upi.getAttribute('required')!==null,product.required_upi);await upi.fill('dummy@upi');}else assert.equal(await page.getByLabel(/^UPI ID/).count(),0);
 if(all){if(!product.hidden_pan){const pan=page.getByLabel(/^PAN/);await pan.waitFor();assert.equal(await pan.getAttribute('required')!==null,true);await pan.fill('ABCDE1234F');}else assert.equal(await page.getByLabel(/^PAN/).count(),0);}
}
try{
 const employee=await context(world.employee_refresh);
 for(const [i,product] of world.products.entries()){
  page=employee.p;stage=`staff-${i}`;await page.goto(origin+'/leads/document-collection');
  await page.getByRole('button',{name:/Add Customer/}).click();
  await page.getByRole('button',{name:new RegExp(product.name)}).click();
  await page.getByLabel('Customer mobile',{exact:true}).fill(`98710000${10+i}`);
  await page.getByLabel('Full Name',{exact:true}).fill(`Dummy Employee Applicant ${i}`);
  await page.getByLabel('Customer Date of Birth',{exact:true}).fill('15/08/1990');
  await page.getByLabel(/^Loan Amount/).fill('50000');await fields(product);
  await shot(`employee-${i}`);
  const response=page.waitForResponse(r=>r.url().endsWith('/staff-customer-intake')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Save Draft',exact:true}).click();assert.equal((await response).status(),200);
 }
 const partner=await context(world.partner_refresh);
 for(const [i,product] of world.products.entries()){
  page=partner.p;stage=`partner-${i}`;await page.goto(origin+'/referral-portal/add-customer');
  await page.getByLabel(/Loan Product/).selectOption(product.id);
  await page.getByLabel('Customer Name',{exact:true}).fill(`Dummy Partner Applicant ${i}`);
  await page.getByLabel('Customer Mobile',{exact:true}).fill(`98720000${10+i}`);
  await page.getByLabel('Customer Date of Birth',{exact:true}).fill('15/08/1990');
  await page.getByLabel(/^Loan Amount/).fill('50000');await fields(product);
  await page.getByRole('checkbox',{name:/customer's authorization/}).check();await shot(`partner-${i}`);
  await page.getByRole('button',{name:'Save Customer Draft',exact:true}).click();
  await page.waitForURL(/\/referral-portal\/applications\/[a-f0-9]{24}$/);
 }
 const customer=await context(null,390);page=customer.p;stage='self-registration';
 await page.goto(origin+'/register');await page.getByLabel('Mobile Number',{exact:true}).fill('9873000010');
 await page.getByLabel('Create 4-Digit PIN',{exact:true}).fill('0472');await page.getByLabel('Confirm 4-Digit PIN',{exact:true}).fill('0472');
 await page.getByRole('button',{name:'Send OTP',exact:true}).click();await page.getByLabel('4-digit SMS OTP',{exact:true}).fill('8621');
 await page.getByRole('button',{name:'Verify OTP',exact:true}).click();await page.waitForURL('**/portal/applications/new');
 for(const [i,product] of world.products.entries()){
  page=customer.p;stage=`customer-${i}`;await page.goto(origin+'/portal/applications/new');await page.getByRole('button',{name:new RegExp(product.name)}).click();
  await page.waitForURL(/\/portal\/applications\/[a-f0-9]{24}$/);await page.getByLabel('Full Name',{exact:true}).fill('Dummy Self Applicant');
  await page.getByLabel(/^Loan Amount/).fill('50000');await page.getByRole('button',{name:'Continue',exact:true}).click();await fields(product,false);
  await shot(`customer-payment-${i}`);await page.getByRole('button',{name:'Continue',exact:true}).click();
  if(!product.hidden_pan){await page.getByLabel(/^PAN/).fill('ABCDE1234F');assert.equal(await page.getByLabel(/^PAN/).getAttribute('required')!==null,true);}else assert.equal(await page.getByLabel(/^PAN/).count(),0);
  await page.getByRole('button',{name:'Save and continue later',exact:true}).click();await page.waitForURL('**/portal/applications');
 }
 const linkCustomer=await context(null,390);page=linkCustomer.p;stage='link-customer-registration';
 await page.goto(origin+'/register');await page.getByLabel('Mobile Number',{exact:true}).fill('9873000020');
 await page.getByLabel('Create 4-Digit PIN',{exact:true}).fill('0472');await page.getByLabel('Confirm 4-Digit PIN',{exact:true}).fill('0472');
 await page.getByRole('button',{name:'Send OTP',exact:true}).click();await page.getByLabel('4-digit SMS OTP',{exact:true}).fill('8621');
 await page.getByRole('button',{name:'Verify OTP',exact:true}).click();await page.waitForURL('**/portal/applications/new');
 for(const [i,product] of world.products.entries()){
  page=partner.p;stage=`generate-link-${i}`;await page.goto(origin+'/referral-portal/customer-links');await page.getByLabel(/Loan Product/).selectOption(product.id);
  const linkResult=page.waitForResponse(r=>r.url().endsWith('/customer-links')&&r.request().method()==='POST');await page.getByRole('button',{name:'Generate Link',exact:true}).click();
  const link=(await (await linkResult).json()).data;
  page=linkCustomer.p;await page.goto(origin+link.path);await page.getByLabel('Full Name',{exact:true}).fill('Dummy Link Applicant');
  await page.getByLabel(/^Loan Amount/).fill('50000');await fields(product);await shot(`link-${i}`);
  await page.getByRole('region',{name:'Referral authorization'}).getByRole('checkbox').check();await page.getByRole('button',{name:'Continue',exact:true}).click();
  await page.waitForURL(/\/portal\/applications\/[a-f0-9]{24}$/);await page.getByRole('heading',{name:'Required Documents',exact:true}).waitFor();
 }
 const owner=await context(world.owner_refresh);page=owner.p;stage='kyc-reorder';await page.goto(origin+'/referral-partners/kyc-configuration');
 await page.getByText(`Published version: ${world.kyc_version}.`,{exact:false}).waitFor();
 const labels=page.getByLabel('Field label',{exact:true});
 for(let turns=0;turns<100;turns++){
  const values=await labels.evaluateAll(nodes=>nodes.map(n=>n.value));
  if(values.indexOf('UPI ID')<values.indexOf('Masked e-Aadhaar PDF'))break;
  const card=page.locator('form .space-y-3 > div').filter({has:page.locator('input[value="UPI ID"]')});
  await card.getByRole('button',{name:'Move Up',exact:true}).click();
 }
 const publishResult=page.waitForResponse(r=>r.url().endsWith('/kyc/configuration')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Publish New Form Version',exact:true}).click();const response=await publishResult;assert.equal(response.status(),200);
 const published=(await response.json()).data;assert.equal(published.form_version,world.kyc_version+1);
 await page.getByText(`KYC form version ${published.form_version} published.`,{exact:true}).waitFor();await shot('kyc-published');
 await page.reload();await page.getByText(`Published version: ${published.form_version}.`,{exact:false}).waitFor();
 const fresh=await context(world.fresh_partner_refresh,390);page=fresh.p;stage='new-partner-latest-form';
 await page.goto(origin+'/referral-portal/kyc');await page.getByLabel(/Aadhaar Document Type/).selectOption('pdf');
 const upi=page.getByLabel(/^UPI ID/);await upi.waitFor();
 const pdf=page.getByText(/^Masked e-Aadhaar PDF\s*\*/).first();await pdf.waitFor();
 const before=await upi.evaluate((node,pdfNode)=>!!(node.compareDocumentPosition(pdfNode)&Node.DOCUMENT_POSITION_FOLLOWING),await pdf.elementHandle());assert(before);
 await shot('fresh-partner-new-version');assert.deepEqual(errors,[]);
 console.log(JSON.stringify({consumer_scenarios:12,employee:true,partner:true,customer_registration:true,partner_link:true,kyc_published_id:published.id,kyc_version:published.form_version}));
}catch(e){if(page){await page.screenshot({path:`${out}/failure.png`,fullPage:true}).catch(()=>{});await writeFile(`${out}/failure.txt`,await page.locator('body').innerText().catch(()=>''));}throw new Error(`${stage}: ${e.stack||e}`);}finally{await browser.close();}
