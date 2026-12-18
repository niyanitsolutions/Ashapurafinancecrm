import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin=`http://127.0.0.1:${process.env.AFS_SYNC_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_SYNC_API_PORT}`;
const width=Number(process.env.AFS_SYNC_WIDTH);
const apps=JSON.parse(process.env.AFS_SYNC_APPS);
const output='frontend/node_modules/.cache/assignment-followup-partner/browser';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
let ctx,page,token,stage='startup';const errors=[];
async function session(mobile,password,role){
  if(ctx){await ctx.unrouteAll({behavior:'ignoreErrors'});await ctx.close();}
  ctx=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
  await ctx.route('**/*',async route=>{
    const url=new URL(route.request().url());
    try{
      if(url.pathname.startsWith('/api/v1/')){
        const response=await route.fetch({url:api+url.pathname+url.search});
        if(url.pathname==='/api/v1/auth/login')token=(await response.json()).data?.access_token;
        return await route.fulfill({response});
      }
      return url.origin===origin?await route.continue():await route.abort();
    }catch(error){if(!/disposed|closed|aborted/i.test(error.message))throw new Error(`Local proxy failure: ${url.pathname}`);}
  });
  page=await ctx.newPage();page.on('pageerror',error=>errors.push(error.message));
  await page.goto(origin+'/login');await page.getByRole('button',{name:role,exact:true}).click();
  await page.getByLabel('Mobile number',{exact:true}).fill(mobile);await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL(url=>url.pathname!=='/login');
}
async function request(path){return page.evaluate(async({path,token})=>{const response=await fetch('/api/v1'+path,{headers:{Authorization:'Bearer '+token}});return {status:response.status,body:await response.json()};},{path,token});}
async function noOverflow(){assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Unexpected page overflow');}
async function daily(){await page.goto(origin+'/daily-operations/follow-ups?search='+encodeURIComponent(apps[0].mobile));await page.getByRole('heading',{name:'Daily Follow-up Data',exact:true}).waitFor();}
try{
  for(let i=0;i<100;i++){try{if((await fetch(origin)).ok)break;}catch{}await new Promise(resolve=>setTimeout(resolve,200));}
  stage='employee-controls';await session('9000080001','InitialPass1!','Employee');await daily();
  await page.getByText(apps[0].name,{exact:true}).waitFor();
  assert.equal(await page.getByRole('button',{name:'Assign Customers',exact:true}).count(),0);
  assert.equal(await page.getByRole('checkbox',{name:'Select Customers on this page'}).count(),0);
  await noOverflow();
  stage='owner-preview';await session('9000000001','OwnerPass1!','Employee');await daily();
  await page.getByRole('checkbox',{name:'Select Customers on this page'}).check();
  await page.getByRole('button',{name:'Assign Customers',exact:true}).click();
  const modal=page.getByRole('dialog',{name:'Assign selected Customers'});
  await modal.getByLabel('Employee',{exact:true}).selectOption({label:'Team 1'});
  await modal.getByRole('button',{name:'Preview assignments'}).click();
  await modal.getByRole('button',{name:'Confirm assignment (1)'}).waitFor();
  const before=await request('/applications?customer_id='+apps[0].customer_id);
  assert.equal(before.status,200);assert.equal(before.body.data.length,2);
  await modal.getByRole('button',{name:'Confirm assignment (1)'}).click();await modal.getByText('assigned',{exact:true}).waitFor();
  await noOverflow();await page.screenshot({path:`${output}/${width}-owner-bulk.png`,fullPage:true});
  await modal.getByRole('button',{name:'Close',exact:true}).click();
  const after=await request('/applications?customer_id='+apps[0].customer_id);
  assert.equal(after.body.data.length,2);assert(after.body.data.every(row=>row.assigned_to_name==='Team 1'));
  stage='previous-employee';await session('9000080001','InitialPass1!','Employee');await daily();await page.getByText(/No records match these filters/).waitFor();
  stage='next-employee';await session('9000080002','InitialPass1!','Employee');await daily();await page.getByText(apps[0].name,{exact:true}).waitFor();
  assert.equal(await page.getByRole('button',{name:'Assign Customers',exact:true}).count(),0);
  for(const app of apps)await page.getByRole('button',{name:new RegExp(app.application_code)}).first().waitFor();
  await noOverflow();await page.screenshot({path:`${output}/${width}-employee.png`,fullPage:true});
  stage='partner-update';const index=Number(apps[0].mobile.charAt(6));
  const mobile=index===0?'9700000001':`97000992${String(index).padStart(2,'0')}`;
  await session(mobile,'PartnerPass1!','Partner');await page.goto(origin+'/referral-portal/kyc');
  await page.getByRole('button',{name:'Update KYC Details',exact:true}).click();
  await page.getByText('KYC update in progress. Your previously approved details remain in use until the Owner approves this version.').waitFor();
  const updatedForm=page.getByRole('button',{name:'Review and Apply Updated Form',exact:true});
  try{await updatedForm.waitFor({state:'visible',timeout:3000});await updatedForm.click();}catch(error){if(!/Timeout/.test(error.message))throw error;}
  await page.getByLabel('UPI ID *',{exact:true}).fill(`updated.synthetic${index}@bank`);
  await page.getByRole('button',{name:'Save Draft',exact:true}).click();await page.getByText('KYC draft saved.',{exact:true}).waitFor();
  const beneficiary=await request('/referral-partners/me/payment-details');assert.equal(beneficiary.status,200);assert.equal(beneficiary.body.data.pending_update,true);assert.notEqual(beneficiary.body.data.upi_id,`updated.synthetic${index}@bank`);
  await noOverflow();await page.screenshot({path:`${output}/${width}-partner-version.png`,fullPage:true});
  stage='owner-contract-form';await session('9000000001','OwnerPass1!','Employee');
  await page.goto(origin+'/commission-rules?partner_id='+beneficiary.body.data.partner_id);
  await page.getByRole('button',{name:'Create Product Contracts',exact:true}).click();
  const contract=page.getByRole('dialog',{name:'Create product contracts'});
  await contract.getByLabel('Partner',{exact:true}).locator(`option[value="${beneficiary.body.data.partner_id}"]`).waitFor({state:'attached'});
  await page.waitForFunction(id=>document.querySelector('[role="dialog"] select[aria-label="Partner"]')?.value===id,beneficiary.body.data.partner_id);
  assert.equal(await contract.getByLabel('Partner',{exact:true}).inputValue(),beneficiary.body.data.partner_id);
  await contract.getByRole('checkbox').first().check();await contract.getByRole('checkbox').nth(1).check();
  assert.equal(await contract.getByLabel('Rate / Amount',{exact:true}).count(),2);
  await noOverflow();await page.screenshot({path:`${output}/${width}-contracts.png`,fullPage:true});
  assert.deepEqual(errors,[]);
  const result={width,assignment_verified:true,owner_bulk:true,employee_controls_hidden:true,previous_employee_denied:true,partner_version_baseline:true,independent_product_form:true,page_errors:errors};
  await writeFile(`${output}/${width}-result.json`,JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}catch(error){if(page)await page.screenshot({path:`${output}/${width}-failure.png`,fullPage:true});console.error(JSON.stringify({stage,error:error.message,dialogs:page?await page.getByRole("dialog").allTextContents():[]}));process.exitCode=1;}
finally{if(ctx){await ctx.unrouteAll({behavior:'ignoreErrors'});await ctx.close();}await browser.close();}
