import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const seed=JSON.parse(process.env.AFS_DEV_TRACKER_SEED);
const origin='http://127.0.0.1:18802',api='http://127.0.0.1:18801/api/v1';
const labels={development:'Development',unit_testing:'Unit Testing',developer_approval:'Developer Approval',owner_approval:'Owner Approval',final_result:'Final Result'};
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const contexts=new Set();
async function login(index,width){
 const context=await browser.newContext({viewport:{width,height:1000},acceptDownloads:true});contexts.add(context);
 await context.route('**/api/v1/**',route=>{const url=new URL(route.request().url());return route.continue({url:'http://127.0.0.1:18801'+url.pathname+url.search});});
 const response=await context.request.post(api+'/auth/login',{data:{mobile:seed.mobiles[index],password:'InitialPass1!'}});
 assert.equal(response.status(),200,await response.text());const auth=(await response.json()).data;
 await context.addInitScript(token=>{if(!localStorage.getItem('afs_refresh_token'))localStorage.setItem('afs_refresh_token',token);},auth.refresh_token);
 const page=await context.newPage();const errors=[];page.on('pageerror',error=>errors.push(error.message));
 return{context,page,headers:{Authorization:'Bearer '+auth.access_token},errors};
}
async function taskRow(page,name){const row=page.getByRole('row').filter({hasText:name});await row.waitFor();return row;}
async function stage(session,name,type,status,completed,responsible){
 const {page}=session;const row=await taskRow(page,name);
 await row.getByRole('button',{name:`Edit ${labels[type]} for ${name}`,exact:true}).click();
 const modal=page.getByRole('dialog',{name:'Edit '+labels[type],exact:true});await modal.waitFor();
 await modal.getByLabel('Status',{exact:true}).selectOption(status);
 if(completed)await modal.getByLabel('Completed Date',{exact:true}).fill(completed);
 if(responsible)await modal.getByLabel('Responsible Person',{exact:true}).selectOption(responsible);
 await modal.getByRole('button',{name:'Save stage',exact:true}).click();await modal.waitFor({state:'hidden'});
 await (await taskRow(page,name)).getByText(status,{exact:true}).first().waitFor();
}
async function comment(session,name,type,text){
 const row=await taskRow(session.page,name);
 await row.getByRole('button',{name:`${labels[type]} comments for ${name}`,exact:true}).click();
 const panel=session.page.getByRole('dialog',{name:'Comments history',exact:true});
 await panel.getByLabel('New comment',{exact:true}).fill(text);
 await panel.getByRole('button',{name:'Add Comment',exact:true}).click();
 await panel.getByRole('listitem').filter({hasText:text}).waitFor();
 const entries=await panel.getByRole('listitem').allTextContents();assert.match(entries[0],new RegExp(text));
 await panel.getByRole('button',{name:'Close',exact:true}).click();
}
try{
 for(const width of seed.widths ?? [390,768,1366]){
  const name='Customer Portal Development '+width;
  let owner=await login(0,width);await owner.page.goto(origin+'/dev-tracker');
  await owner.page.getByRole('heading',{name:'Dev Tracker',exact:true}).waitFor();
  if(width<1024)await owner.page.getByRole('button',{name:'Open menu',exact:true}).click();
  const nav=owner.page.getByRole('navigation');
  const active=nav.getByRole('link',{name:'Dev Tracker',exact:true});await active.waitFor();assert.equal(await active.getAttribute('aria-current'),'page');
  const menu=await nav.getByRole('link').allTextContents();assert.equal(menu[menu.findIndex(value=>value.includes('Daily Update'))+1].trim(),'Dev Tracker');
  await active.click();
  await owner.page.getByRole('button',{name:'Add Item',exact:true}).click();
  const create=owner.page.getByRole('dialog',{name:'Add development task',exact:true});
  await create.getByLabel('Task Name',{exact:true}).fill(name);
  await create.getByLabel('Description',{exact:true}).fill('Synthetic end-to-end development delivery');
  await create.getByLabel('Assigned Developer / Responsible Person',{exact:true}).selectOption(seed.userIds[1]);
  for(const label of Object.values(labels))await create.getByLabel(label+' Due Date',{exact:true}).fill('12/12/2026');
  await create.getByRole('button',{name:'Save task',exact:true}).click();await create.waitFor({state:'hidden'});
  await taskRow(owner.page,name);
  await stage(owner,name,'development','In Progress');
  await comment(owner,name,'development','  Development API and UI integrated\n  ');
  await stage(owner,name,'development','Completed','11/12/2026');
  await stage(owner,name,'unit_testing','In Progress');
  await comment(owner,name,'unit_testing','First unit test pass');
  await comment(owner,name,'unit_testing','Second unit test pass');
  const row=await taskRow(owner.page,name);await row.getByRole('button',{name:`Unit Testing comments for ${name}`,exact:true}).click();
  let panel=owner.page.getByRole('dialog',{name:'Comments history',exact:true});await panel.getByText('Second unit test pass',{exact:true}).waitFor();
  let comments=await panel.getByRole('listitem').allTextContents();assert.match(comments[0],/Second unit test pass/);assert.match(comments[1],/First unit test pass/);
  await panel.getByRole('button',{name:'Close',exact:true}).click();
  await stage(owner,name,'unit_testing','Completed','12/12/2026');
  await stage(owner,name,'developer_approval','Pending',undefined,seed.userIds[2]);
  const listing=await owner.context.request.get(api+'/dev-tracker?search='+encodeURIComponent(name),{headers:owner.headers});assert.equal(listing.status(),200);let saved=(await listing.json()).data.items[0];
  await owner.context.unrouteAll({behavior:'wait'});await owner.context.close();
  const reviewer=await login(2,width);await reviewer.page.goto(origin+'/dev-tracker');
  await stage(reviewer,name,'developer_approval','Approved','12/12/2026');
  assert.equal(await reviewer.page.getByRole('button',{name:`Edit Owner Approval for ${name}`,exact:true}).count(),0);
  await reviewer.context.unrouteAll({behavior:'wait'});await reviewer.context.close();
  owner=await login(0,width);await owner.page.goto(origin+'/dev-tracker');
  await stage(owner,name,'owner_approval','Approved','12/12/2026');
  await stage(owner,name,'final_result','Completed','12/12/2026');
  await owner.page.reload();const completed=await taskRow(owner.page,name);
  await completed.getByRole('cell').nth(1).getByText('Completed',{exact:true}).waitFor();
  const details=await owner.context.request.get(api+'/dev-tracker/'+saved.id,{headers:owner.headers});assert.equal(details.status(),200);saved=(await details.json()).data;
  assert.equal(saved.overall_status,'Completed');assert.equal(saved.stages.length,5);
  assert.equal(saved.stages.find(stage=>stage.type==='development').completed_date.slice(0,10),'2026-12-11');
  assert.equal(saved.stages.find(stage=>stage.type==='unit_testing').comment_count,2);
  assert(saved.stages.every(stage=>stage.due_date.startsWith('2026-12-12')&&stage.completed_date));
  await completed.getByRole('button',{name:'Activity',exact:true}).click();
  panel=owner.page.getByRole('dialog',{name:'Task activity',exact:true});await panel.getByText('task completed',{exact:true}).waitFor();
  assert(await panel.getByText('approval granted',{exact:true}).count()>=2);await panel.getByRole('button',{name:'Close',exact:true}).click();
  for(const format of ['Excel','PDF']){
   const download=owner.page.waitForEvent('download');await owner.page.getByRole('button',{name:'Export '+format,exact:true}).click();
   const artifact=await download;assert.match(artifact.suggestedFilename(),format==='Excel'?/\.xlsx$/:/\.pdf$/);assert.equal(await artifact.failure(),null);
  }
  assert.equal(await owner.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);assert.deepEqual(owner.errors,[]);
  await owner.page.getByRole('table').evaluate(table=>{table.parentElement.scrollLeft=0;});
  await owner.page.screenshot({path:fileURLToPath(new URL('../frontend/node_modules/.cache/dev-tracker-'+width+'.png',import.meta.url)),fullPage:true});
  await owner.page.goto(origin+'/daily-operations/follow-ups');await owner.page.getByText('Daily Follow-up Data',{exact:true}).first().waitFor();
  await owner.context.unrouteAll({behavior:'wait'});await owner.context.close();
  const worker=await login(1,width);await worker.page.goto(origin+'/dev-tracker');await taskRow(worker.page,name);
  assert.equal(await worker.page.getByRole('button',{name:`Edit Developer Approval for ${name}`,exact:true}).count(),0);
  assert.equal(await worker.page.getByRole('button',{name:`Edit Owner Approval for ${name}`,exact:true}).count(),0);
  for(const type of ['developer_approval','owner_approval']){
   const denied=await worker.context.request.patch(api+'/dev-tracker/'+saved.id+'/stages/'+type,{headers:worker.headers,data:{status:'Approved',completed_date:'2026-12-12',version:saved.stages.find(stage=>stage.type===type).version}});assert.equal(denied.status(),403);
  }
  await worker.page.reload();await taskRow(worker.page,name);assert.equal(await worker.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await worker.context.unrouteAll({behavior:'wait'});await worker.context.close();
  console.log(`PASS ${width}px: real task + five stages, latest-first comments, separate reviewer/owner approvals, completed dates, refresh/relogin, exports, backend denials, native sidebar and Daily Update`);
 }
}finally{for(const context of contexts)await context.close().catch(()=>{});await browser.close();}
