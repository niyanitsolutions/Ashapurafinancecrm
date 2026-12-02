import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const fixture=JSON.parse(process.env.AFS_PERMISSION_FIXTURE);
const base='http://127.0.0.1:5178';
const output='docs/screenshots/employee-permission-audit';
await mkdir(output,{recursive:true});
await writeFile('.pytest_cache/permission-browser-progress.json',JSON.stringify({stage:'launching browser'}));
const browser=await chromium.launch({executablePath:process.env.AFS_CHROME_BINARY || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results=[];
const leadTabs=['/leads','/leads/my','/leads/document-collection','/leads/rejected','/leads/assigned'];
const loanTabs=['cases','credit-evaluation','offer-acceptance','additional-documents','rv-ov-ref','esign-nach-kyc','final-evaluation','send-for-disbursement','disbursements','on-hold','rejected'].map(p=>'/loan-management/'+p);
const insuranceTabs=['fresh-leads','policy-document','policy-login','payment','policy-issued','re-eligible','rejected','on-hold','advisors','analytics'].map(p=>'/insurance-management/'+p);
const recruitmentTabs=['fresh','bop','doc-collection','exam-fee-status','examination','re-examination','agency-code','rejected'].map(p=>'/insurance-management/recruitment/'+p);
const dailyTabs=['follow-ups','progress','sessions','issues','transfers'].map(p=>'/daily-operations/'+p);
const otherRoutes=['/dashboard','/customers','/invoices','/voice-assistant','/referral-partners','/reports','/scheduled-reports','/communication','/conversations','/support-tickets','/integrations','/lead-capture','/tasks','/notifications','/profile','/profile/onboarding','/profile/leave','/profile/attendance','/profile/sessions','/profile/login-history','/profile/edit-request','/leads/top-up','/leads/re-eligible','/leads/new','/invoices/new','/roles','/settings','/bin'];
const routes=[...leadTabs,...loanTabs,...insuranceTabs,...recruitmentTabs,...dailyTabs,...otherRoutes];
let stage='start';let currentPage;
try {
 for(let attempt=0;attempt<120;attempt++){try{const response=await fetch(base+'/login',{signal:AbortSignal.timeout(1000)});if(response.ok)break;}catch{}await new Promise(resolve=>setTimeout(resolve,500));}
 for(const account of [...fixture.accounts,{mobile:'9000000001',actions:['view','edit','create'],owner:true}]) {
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  let token=null;
  await context.route('**/api/v1/**',async route=>{try{const u=new URL(route.request().url());const authorization=route.request().headers().authorization;if((u.pathname.endsWith('/my-permissions')||u.pathname.endsWith('/auth/profile'))&&authorization?.startsWith('Bearer '))token=authorization.slice(7);const response=await route.fetch({url:'http://127.0.0.1:18788'+u.pathname+u.search,timeout:45000});if(u.pathname.endsWith('/auth/login')){const body=await response.json();if(body.data?.access_token)token=body.data.access_token;}await route.fulfill({response});}catch(error){if(!/closed|disposed|handled/.test(error.message))throw error;}});
  await context.route('https://**',route=>route.abort());
  const page=await context.newPage();currentPage=page;
  const runtime=[];page.on('pageerror',error=>runtime.push(error.message));
  stage='login '+account.mobile;await writeFile('.pytest_cache/permission-browser-progress.json',JSON.stringify({stage,completed:results.length}));
  await page.goto(base+'/login',{waitUntil:'domcontentloaded',timeout:45000});await page.getByRole('tab',{name:'Employee / Partner',exact:true}).click();
  await page.locator('#internal-mobile').fill(account.mobile);await page.locator('#internal-password').fill(account.owner?'OwnerPass1!':'InitialPass1!');
  await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL('**/dashboard',{timeout:45000});
  const api=async(path,method='GET',payload)=>await page.evaluate(async({path,method,payload,token})=>{
    const response=await fetch('/api/v1'+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},...(payload?{body:JSON.stringify(payload)}:{})});
    return {status:response.status,body:await response.json()};
  },{path,method,payload,token});
  const snapshot=await api('/my-permissions');assert.equal(snapshot.status,200);
  for(const path of routes) {
   stage=account.mobile+' '+path;
   let primary=null;
   if(account.owner||account.actions.includes('view')) {
    if(leadTabs.includes(path))primary=path.endsWith('document-collection')?'/api/v1/leads/document-collection/grouped':'/api/v1/leads';
    else if(loanTabs.includes(path)&&!path.endsWith('disbursements'))primary='/api/v1/loan-cases';
    else if(insuranceTabs.includes(path)&&!path.endsWith('analytics'))primary=path.endsWith('advisors')?'/api/v1/advisors':'/api/v1/insurance-cases';
    else if(recruitmentTabs.includes(path))primary=path.endsWith('agency-code')?'/api/v1/advisors':'/api/v1/recruitment-leads';
   }
   if(dailyTabs.includes(path)&&!path.endsWith('transfers'))primary='/api/v1/daily-operations/'+path.split('/').at(-1);
   const responseReady=primary?page.waitForResponse(response=>new URL(response.url()).pathname===primary&&response.request().method()==='GET',{timeout:45000}):null;
   await page.goto(base+path);
   if(responseReady){const response=await responseReady;assert.equal(response.status(),200,stage+' primary API '+response.status());}
   await page.waitForFunction(()=>{const m=document.querySelector('main');return m && m.innerText.trim() && !/Loading (permissions|Daily Update permissions|Loan Management permissions)/.test(m.innerText);},{},{timeout:45000});
   assert.equal(await page.getByText('Unexpected Application Error!',{exact:true}).count(),0,stage);
   assert.equal(await page.getByText('Loading Daily Update permissions...',{exact:true}).count(),0,stage);
   if(results.length%10===0)await writeFile('.pytest_cache/permission-browser-progress.json',JSON.stringify({stage,completed:results.length}));
   results.push({account:account.owner?'Owner':account.actions.join('+')||'restricted',route:path,url:new URL(page.url()).pathname,rendered:true});
  }
  if(!account.owner){
   stage='lead buttons '+account.mobile;
   const permissionsReady=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/my-permissions'&&response.status()===200);
   const leadsReady=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/leads'&&response.request().method()==='GET');
   await page.goto(base+'/leads');await permissionsReady;assert.equal((await leadsReady).status(),account.actions.includes('view')?200:403);
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   if(account.actions.includes('view')) {
    await page.getByText('Audit '+account.mobile,{exact:true}).waitFor();
    assert.equal(await page.getByRole('link',{name:'View',exact:true}).count(),1);
    assert.equal(await page.getByRole('link',{name:'Edit',exact:true}).count(),account.actions.includes('edit')?1:0);
    assert.equal(await page.getByRole('button',{name:'Follow Up',exact:true}).count(),account.actions.includes('edit')?1:0);
   }
   assert.equal(await page.getByRole('link',{name:'Create Lead',exact:true}).count(),account.actions.includes('create')?1:0);
   assert.equal(await page.getByRole('button',{name:'Delete',exact:true}).count(),0);
   assert.equal((await api('/leads/'+fixture.accounts[(fixture.accounts.indexOf(account)+1)%4].lead_id)).status,403);
   const patch=await api('/leads/'+account.lead_id,'PATCH',{remarks:'Synthetic browser authorization check'});
   assert.equal(patch.status,account.actions.includes('edit')?200:403);
   if(account.actions.includes('edit')) {
    await page.getByRole('button',{name:'Follow Up',exact:true}).click();
    await page.getByRole('dialog').getByLabel('Comment',{exact:true}).fill('Browser permission follow-up');
    await page.getByRole('button',{name:'Save Update',exact:true}).click();await page.getByText('Follow-up saved.',{exact:true}).waitFor();
    await page.getByRole('dialog').getByRole('button',{name:'Close',exact:true}).last().click();
    await page.getByRole('link',{name:'Edit',exact:true}).click();
    await page.getByLabel('Full Name',{exact:true}).fill('Browser Edited Prospect');
    await page.getByRole('button',{name:/Save changes/i}).click();
    await page.getByRole('button',{name:'Edit',exact:true}).waitFor();
    assert.equal((await api('/leads/'+account.lead_id)).body.data.full_name,'Browser Edited Prospect');
    await page.goto(base+'/leads/document-collection');await page.getByRole('button',{name:'Update',exact:true}).first().click();await page.getByRole('dialog').waitFor();
   }
   if(account.actions.includes('create')) {
    await page.goto(base+'/leads/new');await page.getByRole('heading',{name:'Create Lead',exact:true}).waitFor();
    // Persist through the protected create API after opening the authorized form.
    const master=await api('/leads/lookup');
    const created=await api('/leads','POST',{full_name:'Browser Created Prospect',mobile:'9613333399',source_id:master.body.data.sources[0].id,product_category:'loan',product_id:master.body.data.loan_products[0].id});
    assert.equal(created.status,200,JSON.stringify(created.body));
   }
   await page.goto(base+'/daily-operations/follow-ups');await page.getByRole('button',{name:/Add record/}).waitFor();
   const daily=await api('/daily-operations/follow-ups','POST',{date:'2026-12-01',remarks_date:'2026-12-01',customer_name:'Audit Daily '+account.mobile,customer_number:account.mobile,bank:'Synthetic Bank',status:'NEXT FOLLOW UP',next_action:'Call',due_date:'2026-12-02'});
   assert.equal(daily.status,200,JSON.stringify(daily.body));account.daily_id=daily.body.data.id;
   assert.equal((await api('/daily-operations/follow-ups/'+account.daily_id,'DELETE',{version:1})).status,403);
   await page.reload();await page.getByText('Audit Daily '+account.mobile,{exact:true}).waitFor();
   await page.goto(base+'/employees');await page.waitForURL('**/profile');
  }else{
   await page.goto(base+'/employees');await page.getByRole('link',{name:'View',exact:true}).first().waitFor();
   for(const name of ['View','Edit'])assert(await page.getByRole('link',{name,exact:true}).count()>0);
   for(const name of ['Disable','Reset Password','Delete'])assert(await page.getByRole('button',{name,exact:true}).count()>0);
   const target=fixture.directory_employee;
   const row=page.getByRole('row').filter({hasText:target.mobile});
   await row.getByRole('button',{name:'Disable',exact:true}).click();await row.getByRole('button',{name:'Enable',exact:true}).waitFor();
   await row.getByRole('button',{name:'Enable',exact:true}).click();await row.getByRole('button',{name:'Disable',exact:true}).waitFor();
   await row.getByRole('button',{name:'Reset Password',exact:true}).click();await page.getByRole('dialog').getByRole('button',{name:'Reset Password',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});
   await row.getByRole('link',{name:'Edit',exact:true}).click();await page.getByRole('heading',{name:'Edit Employee',exact:true}).waitFor();
   await page.getByLabel(/First name/i).fill('Directory Updated');await page.getByLabel('Gender',{exact:true}).selectOption('male');await page.getByLabel('Date of birth',{exact:true}).fill('1990-01-01');await page.getByLabel('Joining date',{exact:true}).fill('2025-01-01');await page.getByLabel('Alternative mobile',{exact:true}).fill('9512222298');await page.getByRole('button',{name:'Save Changes',exact:true}).click();await page.waitForURL('**/employees/'+target.id);
   await page.goto(base+'/employees');await page.getByRole('row').filter({hasText:target.mobile}).getByRole('button',{name:'Delete',exact:true}).click();await page.getByRole('dialog').waitFor();
   // Confirm deletion through its existing API; only this disposable test employee is affected.
   const deleted=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/bin/employees/'+target.id&&response.request().method()==='DELETE');
   await page.getByRole('dialog').getByRole('button',{name:'Delete',exact:true}).click();assert.equal((await deleted).status(),200);await page.getByRole('dialog').waitFor({state:'hidden'});
   assert.equal((await api('/leads/'+fixture.accounts[0].lead_id+'/assign','POST',{employee_id:fixture.accounts[1].employee.id})).status,200);

  }
  assert.deepEqual(runtime,[],account.mobile+' runtime errors');
  await page.screenshot({path:output+'/'+account.mobile+'.png',fullPage:true});
  await context.unrouteAll({behavior:'ignoreErrors'});await context.close();
 }
 const context=await browser.newContext();const page=await context.newPage();let reassignmentToken=null;
 await context.route('**/api/v1/**',async route=>{const u=new URL(route.request().url());const response=await route.fetch({url:'http://127.0.0.1:18788'+u.pathname+u.search});if(u.pathname.endsWith('/auth/login'))reassignmentToken=(await response.json()).data?.access_token;await route.fulfill({response});});
 await page.goto(base+'/login',{waitUntil:'domcontentloaded',timeout:45000});await page.getByRole('tab',{name:'Employee / Partner',exact:true}).click();await page.locator('#internal-mobile').fill(fixture.accounts[0].mobile);await page.locator('#internal-password').fill('InitialPass1!');await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL('**/dashboard');
 const protectedStatus=async path=>await page.evaluate(async({path,token})=>(await fetch('/api/v1'+path,{headers:{Authorization:'Bearer '+token}})).status,{path,token:reassignmentToken});
 assert.equal(await protectedStatus('/leads/'+fixture.accounts[0].lead_id),403);
 assert.equal(await protectedStatus('/daily-operations/follow-ups/'+fixture.linked_daily_id),403);
 await page.evaluate(()=>localStorage.removeItem('afs_refresh_token'));
 await page.goto(base+'/login',{waitUntil:'domcontentloaded'});await page.getByRole('tab',{name:'Employee / Partner',exact:true}).click();await page.locator('#internal-mobile').fill(fixture.accounts[1].mobile);await page.locator('#internal-password').fill('InitialPass1!');await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL('**/dashboard');
 assert.equal(await protectedStatus('/leads/'+fixture.accounts[0].lead_id),200);
 assert.equal(await protectedStatus('/daily-operations/follow-ups/'+fixture.linked_daily_id),200);
 results.push({scenario:'Owner reassignment',previousAssignee:'403 for lead and linked Daily Update',newAssignee:'200 for lead and linked Daily Update'});
 await context.route('**/api/v1/my-permissions',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:{message:'Synthetic permission failure'}})}));
 await page.goto(base+'/daily-operations');await page.getByRole('alert').filter({hasText:'Synthetic permission failure'}).waitFor();await page.getByRole('button',{name:'Retry permissions',exact:true}).waitFor();
 results.push({account:'view+edit',route:'/daily-operations',permissionFailure:'visible retry state'});
 await context.unrouteAll({behavior:'ignoreErrors'});await context.close();
 await writeFile(output+'/results.json',JSON.stringify({results,production_data_touched:false},null,2));console.log(JSON.stringify({passed:results.length,routes:routes.length,accounts:5}));
}catch(error){if(currentPage && !currentPage.isClosed())await currentPage.screenshot({path:'.pytest_cache/permission-browser-failure.png',fullPage:true}).catch(()=>{});await writeFile('.pytest_cache/permission-browser-partial-results.json',JSON.stringify({stage,results,error:error.message},null,2));console.error('Failure at '+stage+': '+error.stack);throw error;}finally{await browser.close();}
