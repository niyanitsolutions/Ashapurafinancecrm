import assert from 'node:assert/strict';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const seed=JSON.parse(process.env.AFS_SIX_FEATURE_SEED);
const origin='http://127.0.0.1:18792',api='http://127.0.0.1:18791/api/v1';
if(process.env.AFS_SIX_PROFILE_INIT==='1'){
 const profile=await chromium.launchPersistentContext(seed.credentialProfile,{executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 await profile.pages()[0].goto(origin+'/login');await profile.close();process.exit(0);
}
const contexts=new Set();
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
async function session(mobile,width){
 const context=width===390&&seed.credentialProfile ? await chromium.launchPersistentContext(seed.credentialProfile,{executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,viewport:{width,height:1000}}) : await browser.newContext({viewport:{width,height:1000}});
 contexts.add(context);
 await context.route('**/api/v1/**',route=>{const url=new URL(route.request().url());return route.continue({url:'http://127.0.0.1:18791'+url.pathname+url.search});});
 const login=await context.request.post(api+'/auth/login',{data:{mobile,password:'InitialPass1!',...(mobile===seed.ownerMobile?{}:{login_role:'employee'})}});
 assert.equal(login.status(),200,await login.text());const auth=(await login.json()).data;
 await context.addInitScript(({token,marker})=>{if(localStorage.getItem('synthetic_session_marker')!==marker){localStorage.clear();localStorage.setItem('afs_refresh_token',token);localStorage.setItem('synthetic_session_marker',marker);}}, {token:auth.refresh_token,marker:crypto.randomUUID()});
 const page=await context.newPage();return{context,page,headers:{Authorization:'Bearer '+auth.access_token}};
}
try{
 for(const [index,width] of [390,768,1366].entries()){
  const {context,page,headers}=await session(seed.ownerMobile,width);const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin+'/daily-operations/follow-ups?record='+seed.workId);
  let modal=page.getByRole('dialog',{name:'Edit record',exact:true});await modal.waitFor();
  const employee=modal.getByLabel('Employee name',{exact:true});await employee.waitFor();
  assert.equal(await employee.inputValue(),'Lucky Kumar');assert.equal(await employee.getAttribute('autocomplete'),'off');
  assert.equal(await employee.getAttribute('name'),'daily_record_employee_label');
  assert.equal(await employee.isDisabled(),true);
  const comments=modal.getByLabel('Comment History');await comments.getByText('Oldest comment',{exact:true}).waitFor();
  const before=await comments.getByRole('listitem').allTextContents();assert.match(before[0],/Oldest comment/);
  await modal.getByLabel("Today's case status / remarks",{exact:true}).fill('Newest browser comment '+width);
  await modal.getByLabel('Follow-up status',{exact:true}).selectOption('REJECTED');
  assert.equal(await modal.getByLabel('Rejection reason',{exact:true}).getAttribute('required'),'');
  await modal.getByLabel('Rejection reason',{exact:true}).fill('Bank declined synthetic application');
  await modal.getByRole('button',{name:'Save changes',exact:true}).click();await modal.waitFor({state:'hidden'});
  await page.goto(origin+'/daily-operations/rejected');
  const row=page.getByRole('row').filter({hasText:seed.customerName});
  try{await row.waitFor();}catch(error){console.log((await page.locator('body').innerText()).slice(0,6000));throw error;}
  await row.getByText('Bank declined synthetic application',{exact:true}).waitFor();
  await row.getByRole('button',{name:'History',exact:true}).click();
  const view=page.getByRole('dialog',{name:'Record history',exact:true});
  await view.getByLabel('Comment History').getByText('Oldest comment',{exact:true}).waitFor();
  const ordered=await view.getByLabel('Comment History').getByRole('listitem').allTextContents();
  assert.match(ordered[0],/Oldest comment/);assert.match(ordered.at(-1),new RegExp('Newest browser comment '+width));
  assert.equal(await view.getByRole('button',{name:'Save changes',exact:true}).count(),0);
  await page.goto(origin+'/leads/document-collection');
  await page.getByRole('button',{name:'+ Add Customer',exact:true}).click();
  const add=page.getByRole('dialog',{name:'Add Customer',exact:true});
  await add.getByRole('button',{name:/Six Feature Loan/}).click();
  await add.getByLabel('Customer mobile',{exact:true}).waitFor();
  assert.equal(await add.getByText('Your Details',{exact:true}).count(),0);
  for(const label of ['Address Line 2','City','State','Pincode','Country','Aadhaar Number']) assert.equal(await add.getByLabel(label,{exact:true}).count(),0);
  await page.goto(origin+'/bin');await page.getByRole('heading',{name:'Bin',exact:true}).waitFor();
  if(index===0){
   let binrow=page.getByRole('row').filter({hasText:'Synthetic Ravi'});await binrow.waitFor();
   await binrow.getByRole('button',{name:'Restore',exact:true}).click();
   await page.getByRole('dialog').getByRole('button',{name:'Restore',exact:true}).click();await binrow.waitFor({state:'hidden'});
   assert.equal((await context.request.delete(api+'/bin/customers/'+seed.binCustomerId,{headers})).status(),200);
   await page.reload();binrow=page.getByRole('row').filter({hasText:'Synthetic Ravi'});await binrow.waitFor();
   await binrow.getByRole('button',{name:'Permanently Delete',exact:true}).click();
   const confirm=page.getByRole('dialog');await confirm.getByText(/cannot be undone/).waitFor();
   await confirm.getByRole('button',{name:'Cancel',exact:true}).click();await binrow.waitFor();
   await binrow.getByRole('button',{name:'Permanently Delete',exact:true}).click();
   await page.getByRole('dialog').getByRole('button',{name:'Permanently Delete',exact:true}).click();await binrow.waitFor({state:'hidden'});
   await page.goto(origin+'/daily-operations/follow-ups?record='+seed.disburseId);
   modal=page.getByRole('dialog',{name:'Edit record',exact:true});await modal.waitFor();
   await modal.getByLabel('Follow-up status',{exact:true}).selectOption('DISBURSE');
   for(const label of ['Approved Bank Name','Approved Amount','Disbursed Amount','Disbursement Date','Enable Top-up']) assert.equal(await modal.getByLabel(label,{exact:true}).getAttribute('required'),'');
   await modal.getByRole('button',{name:'Save changes',exact:true}).click();await modal.waitFor();
   await modal.getByLabel('Approved Bank Name',{exact:true}).selectOption(seed.bankName);
   await modal.getByLabel('Approved Amount',{exact:true}).fill('10000');await modal.getByLabel('Disbursed Amount',{exact:true}).fill('9000');
   await modal.getByLabel('Disbursement Date',{exact:true}).fill('12/12/2026');await modal.getByLabel('Enable Top-up',{exact:true}).selectOption('false');
   await modal.getByRole('button',{name:'Save changes',exact:true}).click();await modal.waitFor({state:'hidden'});
  }
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);assert.deepEqual(errors,[]);
  await context.unrouteAll({behavior:'wait'});await context.close();
  const recipient=await session(seed.recipientMobile,width);
  await recipient.page.goto(origin+'/leads/transferred');
  const incoming=recipient.page.getByRole('row').filter({hasText:seed.applicationCode});await incoming.waitFor();
  await incoming.getByRole('button',{name:'Update',exact:true}).click();
  const update=recipient.page.getByRole('dialog');await update.getByRole('heading',{name:'Original application details and documents',exact:true}).waitFor();
  await update.getByLabel('Comment History').getByText('Oldest comment',{exact:true}).waitFor();
  await update.getByRole('button',{name:'Cancel',exact:true}).click();
  await incoming.getByRole('button',{name:'Transfer',exact:true}).click();
  const transfer=recipient.page.getByRole('dialog',{name:/Transfer/});
  await transfer.getByLabel('Search destination employees',{exact:true}).fill('Anand');
  await transfer.getByRole('option',{name:/Anand/}).waitFor({state:'attached'});
  await transfer.getByRole('combobox').selectOption({label:'Anand (TEST-0)'});
  assert.equal(await recipient.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await recipient.context.unrouteAll({behavior:'wait'});await recipient.context.close();
  const portal=await browser.newContext({viewport:{width,height:1000}});
  await portal.route('**/api/v1/**',route=>{const url=new URL(route.request().url());return route.continue({url:'http://127.0.0.1:18791'+url.pathname+url.search});});
  await portal.addInitScript(token=>{if(!localStorage.getItem('afs_refresh_token'))localStorage.setItem('afs_refresh_token',token);},seed.portalRefresh);
  const customer=await portal.newPage();await customer.goto(origin+'/portal/applications/'+seed.applicationId);
  await customer.getByText('Application Details',{exact:true}).or(customer.getByText('Draft',{exact:true}).first()).first().waitFor();
  assert.equal(await customer.getByText('Your Details',{exact:true}).count(),0);
  assert.equal(await customer.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  seed.portalRefresh=await customer.evaluate(()=>localStorage.getItem('afs_refresh_token'));
  await portal.unrouteAll({behavior:'wait'});await portal.close();
  console.log(`PASS ${width}px: Bin confirmation, removed duplicate section, same rejected row, chronological comments, non-credential employee input, transferred details and return destination`);
 }
}finally{for(const context of contexts)await context.close().catch(()=>{});await browser.close();}
