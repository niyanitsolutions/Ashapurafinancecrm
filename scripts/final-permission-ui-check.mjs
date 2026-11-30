import assert from 'node:assert/strict';
import {mkdir,writeFile,access} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const f=JSON.parse(process.env.AFS_FINAL_FIXTURE), origin='http://127.0.0.1:5175', api='http://127.0.0.1:18775/api/v1';
await mkdir(f.output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results=[];let stage='start',active;
async function login(mobile){
 const context=await browser.newContext({viewport:{width:1366,height:1000}});
 await context.route('**/api/v1/**',async route=>{try{const url=new URL(route.request().url());const response=await route.fetch({url:'http://127.0.0.1:18775'+url.pathname+url.search});await route.fulfill({response});}catch(e){if(!/closed|disposed|already handled/.test(e.message))throw e;}});
 await context.route('https://**',r=>r.abort());
 const page=await context.newPage();active=page;
 await page.goto(origin+'/login');await page.getByRole('tab',{name:'Employee / Partner',exact:true}).click();
 await page.locator('#internal-mobile').fill(mobile);await page.locator('#internal-password').fill('InitialPass1!');
 const response=page.waitForResponse(r=>r.url().includes('/auth/login')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Log in',exact:true}).click();const body=await (await response).json();assert(body.data.access_token);
 await page.waitForURL('**/dashboard');
 return {context,page,headers:{Authorization:`Bearer ${body.data.access_token}`}};
}
async function request(session,method,path,data){const response=await session.context.request.fetch(api+path,{method,headers:session.headers,data});return {status:response.status(),body:await response.json()};}
async function collection(session,record,view,edit,label){
 stage=label;await session.page.goto(origin+'/leads/document-collection?search='+encodeURIComponent(record.code));
 if(view){await session.page.getByRole('link',{name:'View',exact:true}).first().waitFor();
  if(edit){await session.page.getByRole('button',{name:'Update',exact:true}).first().waitFor();await session.page.getByRole('button',{name:'Update',exact:true}).first().click();await session.page.getByRole('dialog').waitFor();await session.page.getByRole('dialog').getByRole('button',{name:'Move to Daily Follow-up',exact:true}).or(session.page.getByRole('dialog').getByRole('link',{name:'Open Daily Follow-up',exact:true})).first().waitFor();}
  else {await session.page.getByRole('table',{name:'Document Collection customers',exact:true}).waitFor();assert.equal(await session.page.getByRole('button',{name:'Update',exact:true}).count(),0);}
 }else{await session.page.getByText(/Access Denied|Missing permission|do not have permission|don't have permission|not authorized|access to this/i).first().waitFor();assert.equal(await session.page.getByRole('button',{name:'Update',exact:true}).count(),0);}
 await session.page.screenshot({path:`${f.output}/${label}.png`,fullPage:true});
}
try{
 for(const [index,view,edit] of [[0,true,true],[1,true,false],[2,false,false]]){
  const s=await login(f.records[index].mobile),r=f.records[index];
  await collection(s,r,view,edit,`employee-${index}`);
  if(edit){const moved=s.page.waitForResponse(response=>response.url().includes(`/applications/${r.application}/move`)&&response.request().method()==='POST');await s.page.getByRole('button',{name:'Move to Daily Follow-up',exact:true}).click();assert.equal((await moved).status(),200);}
  if(view){await s.page.goto(origin+'/leads/document-collection?search='+`LINKED-${index}`);await s.page.getByRole('link',{name:'View',exact:true}).first().waitFor();if(edit){await s.page.getByRole('button',{name:'Update',exact:true}).waitFor();await s.page.getByRole('button',{name:'Update',exact:true}).click();await s.page.getByRole('dialog').waitFor();}else assert.equal(await s.page.getByRole('button',{name:'Update',exact:true}).count(),0);await s.page.screenshot({path:`${f.output}/employee-${index}-lead.png`,fullPage:true});}
  const reads=await request(s,'GET',`/leads/${r.lead}`);
  assert.equal(reads.status,view?200:403,JSON.stringify(reads));
  const stageResult=await request(s,'POST',`/leads/${r.lead}/stage`,{stage:'document_collection'});
  assert.equal(stageResult.status,edit?200:403,JSON.stringify(stageResult));
  const workspace=await request(s,'GET',`/daily-operations/applications/${r.application}/workspace`);
  assert.equal(workspace.status,view?200:403,JSON.stringify(workspace));
  const move=await request(s,'POST',`/daily-operations/applications/${r.application}/move`);
  assert.equal(move.status,edit?200:403,JSON.stringify(move));
  // Exercise the separate legacy direct Application move authorization too.
  const legacy=await request(s,'POST',`/leads/document-collection/applications/${r.legacy}/move-to-loan-management`,{});assert.equal(legacy.status,edit?200:403,JSON.stringify(legacy));
  results.push({case:`employee-${index}`,view,edit,lead_read:reads.status,lead_update:stageResult.status,application_read:workspace.status,application_update:move.status,legacy_application_update:legacy.status});
  await s.context.close();
 }
 const full=await login(f.records[0].mobile),other=f.records[1];
 for(const path of [`/leads/${other.lead}/stage`,`/daily-operations/applications/${other.application}/move`,`/leads/document-collection/applications/${other.application}/move-to-loan-management`]){
  const denied=await request(full,'POST',path,path.endsWith('/stage')?{stage:'document_collection'}:{});assert.equal(denied.status,403,JSON.stringify(denied));results.push({case:'other-owner',path,status:denied.status});
 }
 await full.page.goto(origin+'/leads/document-collection?search='+other.code);
 await full.page.getByText(/No .*found|No .*match|No customers|No records/i).first().waitFor();assert.equal(await full.page.getByRole('button',{name:'Update',exact:true}).count(),0);
 await full.context.close();
 const owner=await login('9000080000');
 await collection(owner,other,true,true,'owner-override');
 const ownerStage=await request(owner,'POST',`/leads/${other.lead}/stage`,{stage:'document_collection'});assert.equal(ownerStage.status,200,JSON.stringify(ownerStage));
 const ownerMove=await request(owner,'POST',`/daily-operations/applications/${other.application}/move`);assert.equal(ownerMove.status,200,JSON.stringify(ownerMove));
 const ownerLegacy=await request(owner,'POST',`/leads/document-collection/applications/${other.legacy}/move-to-loan-management`,{});assert.equal(ownerLegacy.status,200,JSON.stringify(ownerLegacy));
 results.push({case:'owner-override',lead_update:ownerStage.status,application_update:ownerMove.status});
 stage='owner-settings';await owner.page.goto(origin+'/settings/auto-assignment');
 await owner.page.getByLabel('Enable automatic assignment').check();
 for(const index of [0,1])await owner.page.getByLabel(new RegExp(`Team ${index}`)).check();
 await owner.page.getByRole('button',{name:'Save settings',exact:true}).click();await owner.page.getByText('Assignment settings saved.',{exact:true}).waitFor();
 // Real worker runs after Python observes the durable request. No service calls here.
 stage='worker-completion';
 for(let i=0;i<1200;i++){
  const settings=await request(owner,'GET','/leads/auto-assignment');
  if(settings.body.data.sequence===4&&!settings.body.data.distribution_pending)break;
  if(i===1199)throw Error('Worker distribution timeout');await new Promise(r=>setTimeout(r,100));
 }
 const intake=await request(owner,'POST','/leads',f.payload);assert.equal(intake.status,200,JSON.stringify(intake));
 assert.equal(intake.body.data.assigned_to,f.employees[0]);
 results.push({case:'settings-ui-real-worker',existing_assigned:4,new_intake_assigned:1});
 await owner.page.screenshot({path:`f.output/worker-settings.png`.replace('f.output',f.output),fullPage:true});await owner.context.close();
 stage='revoke-after-login';const revoke=await login(f.records[0].mobile);
 await collection(revoke,{...f.records[0],code:'LINKED-0'},true,true,'before-revocation');
 await writeFile(f.output+'/revoke-request','ready');
 for(let i=0;i<600;i++){try{await access(f.output+'/revoke-complete');break;}catch{if(i===599)throw Error('Revocation fixture timeout');await new Promise(r=>setTimeout(r,100));}}
 const denied=await request(revoke,'POST',`/leads/${f.records[0].lead}/stage`,{stage:'document_collection'});assert.equal(denied.status,403,JSON.stringify(denied));
 const deniedApplication=await request(revoke,'POST',`/daily-operations/applications/${f.records[0].application}/move`);assert.equal(deniedApplication.status,403,JSON.stringify(deniedApplication));
 await revoke.page.reload();await revoke.page.getByRole('link',{name:'View',exact:true}).first().waitFor();assert.equal(await revoke.page.getByRole('button',{name:'Update',exact:true}).count(),0);
 await revoke.page.screenshot({path:f.output+'/after-revocation.png',fullPage:true});results.push({case:'revoked-after-login',same_token_lead_update:403,same_token_application_update:403,refresh_hides_update:true});await revoke.context.close();
 await writeFile(f.output+'/browser-results.json',JSON.stringify({results},null,2));console.log(JSON.stringify({results}));
}catch(error){await active?.screenshot({path:f.output+'/failure.png',fullPage:true}).catch(()=>{});console.error(JSON.stringify({stage,error:error.message}));process.exitCode=1;}finally{await browser.close();}
