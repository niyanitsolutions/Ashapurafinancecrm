import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin=`http://127.0.0.1:${process.env.AFS_SYNC_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_SYNC_API_PORT}`;
const width=Number(process.env.AFS_SYNC_WIDTH);
const world=JSON.parse(process.env.AFS_TRANSFER_WORLD);
const output='frontend/node_modules/.cache/unified-transfer/browser';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
let ctx,page,token,stage='startup';
const errors=[],serverErrors=[],consoleErrors=[];
async function session(mobile,password='InitialPass1!'){
  if(ctx){await ctx.unrouteAll({behavior:'ignoreErrors'});await ctx.close();}
  ctx=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
  await ctx.route('**/*',async route=>{
    const url=new URL(route.request().url());
    try{
      if(url.pathname.startsWith('/api/v1/')){
        const response=await route.fetch({url:api+url.pathname+url.search});
        if(response.status()>=500)serverErrors.push({path:url.pathname,status:response.status()});
        if(url.pathname==='/api/v1/auth/login')token=(await response.json()).data?.access_token;
        return await route.fulfill({response});
      }
      return url.origin===origin?await route.continue():await route.abort();
    }catch(error){if(!/disposed|closed|aborted/i.test(error.message))throw error;}
  });
  page=await ctx.newPage();page.on('pageerror',error=>errors.push(error.message));page.on('console',message=>{if(message.type()==='error')consoleErrors.push(message.text());});
  await page.goto(origin+'/login');await page.getByRole('button',{name:'Employee',exact:true}).click();
  await page.getByLabel('Mobile number',{exact:true}).fill(mobile);await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL(url=>url.pathname!=='/login');
}
async function request(path){return page.evaluate(async({path,token})=>{const response=await fetch('/api/v1'+path,{headers:{Authorization:'Bearer '+token}});return {status:response.status,body:await response.json()};},{path,token});}
async function shot(name){assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Page overflow');await page.screenshot({path:`${output}/${width}-${name}.png`,fullPage:true});}
async function transfer(button,destination){
  await button.click();const modal=page.getByRole('dialog',{name:'Transfer Leads / Customers',exact:true});
  await modal.getByRole('option',{name:/Team/}).first().waitFor({state:'attached'});await modal.getByRole('combobox').selectOption(destination);
  await modal.getByRole('checkbox').check();await modal.getByLabel('Transfer reason (optional)').fill('Synthetic browser transfer');
  await modal.getByRole('button',{name:'Confirm Transfer',exact:true}).click();await modal.waitFor({state:'hidden'});
}
async function transferred(search,history=false){
  await page.goto(origin+'/leads/transferred');await page.getByLabel('Search lead code, customer or permitted mobile').fill(search);
  if(history)await page.getByRole('button',{name:'All transfer history',exact:true}).click();
  await page.getByRole('button',{name:'Update',exact:true}).first().waitFor();
}
async function save(remarks){
  await page.getByRole('button',{name:'Update',exact:true}).first().click();
  const modal=page.getByRole('dialog',{name:/Accept Transfer|Update Transferred Follow-up/});
  await modal.getByLabel("Today's case status / remarks",{exact:true}).fill(remarks);
  const bank=modal.getByLabel('Bank / NBFC',{exact:true});
  if(!(await bank.textContent()).includes('selected')){await bank.click();await modal.getByRole('checkbox',{name:/Synthetic Global Bank/}).check();await bank.click();}
  await modal.getByLabel('Next follow-up date',{exact:true}).fill('01/02/2027');
  await modal.getByRole('button',{name:'Save changes',exact:true}).click();await modal.waitFor({state:'hidden'});
}
async function compareViews(search){
  const left=await request('/leads/employee-transfers?active_only=true&search='+encodeURIComponent(search));
  const right=await request('/leads/employee-transfers?daily=true&active_only=true&search='+encodeURIComponent(search));
  assert.equal(left.status,200);assert.equal(right.status,200);assert.deepEqual(left.body.data.items,right.body.data.items);
  return left.body.data.items;
}
try{
  stage='owner-document-transfer';await session('9000000001','OwnerPass1!');
  await page.goto(origin+'/leads/document-collection?search='+world.app_code);
  const applicationRow=page.getByRole('link',{name:world.app_code,exact:true}).first().locator('xpath=ancestor::tr');
  await transfer(applicationRow.getByRole('button',{name:'Transfer',exact:true}),world.b_id);
  await session('9000080002');await transferred(world.app_code);
  let rows=await compareViews(world.app_code);assert.equal(rows.length,1);
  const docs=await request(`/applications/${world.app_id}/documents`);assert.equal(docs.status,200);assert(docs.body.data.some(doc=>doc.id===world.doc_id&&doc.download_url));
  await shot('incoming-document');await save('Receiver accepted complete document work');
  rows=await compareViews(world.app_code);assert.equal(rows[0].status,'accepted');
  await transfer(page.getByRole('button',{name:'Transfer',exact:true}).first(),world.a_id);

  stage='employee-document-round-trip';await session('9000080001');await transferred(world.app_code,true);await save('Returned to original Document Collection');
  await page.goto(origin+'/leads/document-collection?search='+world.app_code);
  const original=page.getByRole('link',{name:world.app_code,exact:true}).first().locator('xpath=ancestor::tr');
  await transfer(original.getByRole('button',{name:'Transfer',exact:true}),world.b_id);
  await session('9000080002');await transferred(world.app_code);await save('Employee B preserved remarks and document history');
  await transfer(page.getByRole('button',{name:'Transfer',exact:true}).first(),world.a_id);
  await session('9000080001');await transferred(world.app_code,true);await save('Original employee received preserved document work');
  await page.goto(origin+'/leads/document-collection?search='+world.app_code);await page.getByRole('link',{name:world.app_code,exact:true}).first().waitFor();
  await shot('document-return');
  const preserved=await request(`/applications/${world.app_id}/documents`);assert.equal(preserved.status,200);assert.equal(preserved.body.data.filter(doc=>doc.id===world.doc_id).length,1);

  stage='daily-round-trip';await page.goto(origin+'/daily-operations/follow-ups?search='+encodeURIComponent(world.daily_name));
  await transfer(page.getByRole('button',{name:'Transfer',exact:true}).first(),world.b_id);
  await session('9000080002');await transferred(world.daily_name);await save('Employee B updated standalone daily remarks');
  const dailyRows=await compareViews(world.daily_name);assert.equal(dailyRows.length,1);assert.equal(dailyRows[0].entity,'daily');
  await page.goto(origin+'/daily-operations/follow-ups?search='+encodeURIComponent(world.daily_name));
  await page.waitForFunction(()=>document.querySelector('[aria-label="transferred count"]')?.textContent==='1'&&document.querySelector('[aria-label="normal count"]')?.textContent==='0');
  await page.getByRole('button',{name:'Transferred',exact:true}).click();
  await page.getByRole('button',{name:'Transfer',exact:true}).first().waitFor();await shot('daily-transferred');
  await transfer(page.getByRole('button',{name:'Transfer',exact:true}).first(),world.a_id);
  await session('9000080001');await transferred(world.daily_name,true);await save('Employee B updated standalone daily remarks');
  await page.goto(origin+'/daily-operations/follow-ups?search='+encodeURIComponent(world.daily_name));
  await page.getByText('Employee B updated standalone daily remarks',{exact:true}).waitFor();
  const final=await request('/daily-operations/follow-ups/'+world.daily_id);assert.equal(final.status,200);assert.equal(final.body.data.id,world.daily_id);assert(final.body.data.history.length>=2);assert(final.body.data.history.some(event=>event.after?.remarks==='Employee B updated standalone daily remarks'));assert.equal(final.body.data.due_date,'2027-02-01');
  await shot('daily-return');

  stage='six-badges';
  const counts=await request('/daily-operations/follow-up-counts?search='+encodeURIComponent(world.daily_name));assert.equal(counts.status,200);
  for(const key of ['normal','transferred','reeligible','disburse','topup','rejected'])assert.equal(await page.getByLabel(`${key} count`,{exact:true}).textContent(),String(counts.body.data[key]));
  assert.equal(counts.body.data.normal,1);assert.equal(counts.body.data.transferred,0);
  await page.getByRole('button',{name:'History',exact:true}).first().click();await page.getByRole('dialog',{name:'Record history'}).waitFor();await shot('daily-history');
  await page.keyboard.press('Escape');
  async function verifyBadges(){
    const current=await request('/daily-operations/follow-up-counts?search='+encodeURIComponent(world.daily_name));assert.equal(current.status,200);
    for(const key of ['normal','transferred','reeligible','disburse','topup','rejected']){
      await page.waitForFunction(({key,value})=>document.querySelector(`[aria-label="${key} count"]`)?.textContent===String(value),{key,value:current.body.data[key]});
    }
    return current.body.data;
  }
  async function chooseStatus(label){
    await page.getByRole('button',{name:'Edit',exact:true}).first().click();
    const modal=page.getByRole('dialog',{name:'Edit record',exact:true});
    await modal.getByLabel('Follow-up status',{exact:true}).selectOption({label});
    return modal;
  }
  stage='badge-rejected';let edit=await chooseStatus('REJECTED WITH REASON');
  await edit.getByLabel('Rejection reason',{exact:true}).fill('Synthetic browser rejection');
  await edit.getByRole('button',{name:'Save changes',exact:true}).click();await edit.waitFor({state:'hidden'});
  await page.waitForFunction(()=>document.querySelector('[aria-label="rejected count"]')?.textContent==='1');
  assert.equal((await verifyBadges()).rejected,1);
  await page.getByRole('button',{name:'Rejected',exact:true}).click();await page.getByLabel('Search',{exact:true}).fill(world.daily_name);
  edit=await chooseStatus('NEXT FOLLOW UP');await edit.getByLabel('Next follow-up date',{exact:true}).fill('01/02/2027');
  await edit.getByRole('button',{name:'Save changes',exact:true}).click();await edit.waitFor({state:'hidden'});
  await page.getByRole('button',{name:'Daily Follow-up Data',exact:true}).click();await page.getByLabel('Search',{exact:true}).fill(world.daily_name);
  stage='badge-reeligible';edit=await chooseStatus('Re-Eligible');await edit.getByLabel('Re-Eligible Date',{exact:true}).fill('18/12/2026');
  await edit.getByRole('button',{name:'Save changes',exact:true}).click();await edit.waitFor({state:'hidden'});
  await page.reload();
  await page.waitForFunction(()=>document.querySelector('[aria-label="reeligible count"]')?.textContent==='1');
  assert.equal((await verifyBadges()).reeligible,1);
  await page.getByRole('button',{name:'Re-Eligible',exact:true}).click();
  edit=await chooseStatus('NEXT FOLLOW UP');await edit.getByLabel('Next follow-up date',{exact:true}).fill('01/02/2027');
  await edit.getByRole('button',{name:'Save changes',exact:true}).click();await edit.waitFor({state:'hidden'});
  await page.getByRole('button',{name:'Daily Follow-up Data',exact:true}).click();
  stage='badge-normal-return';await page.waitForFunction(()=>document.querySelector('[aria-label="normal count"]')?.textContent==='1');
  assert.equal((await verifyBadges()).normal,1);await shot('status-badges');
  stage='financial-badges';await session('9000000001','OwnerPass1!');
  const beforeFinance=await request('/referral-partners/portal/metrics');assert.equal(beforeFinance.status,200);
  await page.goto(origin+'/daily-operations/follow-ups?workflow=disburse');
  const financialRow=page.getByRole('row').filter({hasText:world.financial_app_id});
  await financialRow.getByRole('button',{name:'Edit',exact:true}).click();
  edit=page.getByRole('dialog',{name:'Edit record',exact:true});
  await edit.getByLabel('Enable Top-up',{exact:true}).selectOption('true');
  await edit.getByLabel('Next Eligibility',{exact:true}).selectOption('custom');
  const disbursedDate=await edit.getByLabel('Disbursement Date',{exact:true}).inputValue();
  await edit.getByLabel('Next Eligibility Date',{exact:true}).fill(disbursedDate);
  await edit.getByRole('button',{name:'Save changes',exact:true}).click();await edit.waitFor({state:'hidden'});
  const financialCounts=await request('/daily-operations/follow-up-counts');assert.equal(financialCounts.status,200);const disburseTab=await request("/daily-operations/follow-ups?workflow=disburse");const topupTab=await request("/daily-operations/follow-ups?workflow=topup");assert.equal(financialCounts.body.data.disburse,disburseTab.body.data.total);assert.equal(financialCounts.body.data.topup,topupTab.body.data.total);assert(financialCounts.body.data.disburse>0);assert(financialCounts.body.data.topup>0);
  await page.waitForFunction(value=>document.querySelector('[aria-label="topup count"]')?.textContent===String(value),financialCounts.body.data.topup);
  await page.getByRole('button',{name:'Top-up',exact:true}).click();await page.getByRole('row').filter({hasText:world.financial_app_id}).waitFor();
  await shot('financial-badges');
  const afterFinance=await request('/referral-partners/portal/metrics');assert.equal(afterFinance.status,200);
  for(const key of Object.keys(beforeFinance.body.data).filter(key=>key.endsWith('_minor')))assert.equal(afterFinance.body.data[key],beforeFinance.body.data[key],key);
  assert.deepEqual(errors,[]);assert.deepEqual(serverErrors,[]);assert.deepEqual(consoleErrors,[]);
  const result={width,journeys:6,page_errors:errors,server_errors:serverErrors,console_errors:consoleErrors,counts:counts.body.data};
  await writeFile(`${output}/${width}-result.json`,JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}catch(error){if(page)await page.screenshot({path:`${output}/${width}-failure.png`,fullPage:true});console.error(JSON.stringify({stage,error:error.message,errors,serverErrors,consoleErrors}));process.exitCode=1;}
finally{if(ctx){await ctx.unrouteAll({behavior:'ignoreErrors'});await ctx.close();}await browser.close();}
