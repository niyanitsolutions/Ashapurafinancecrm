import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const seed=JSON.parse(process.env.AFS_DEV_TRACKER_SEED);
const origin='http://127.0.0.1:18802',api='http://127.0.0.1:18801/api/v1';
const labels={development:'Development',unit_testing:'Unit Testing',developer_approval:'Developer Approval',owner_approval:'Owner Approval',final_result:'Final Result'};
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const contexts=new Set();
const calendarVisits=new Set();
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
 if(!calendarVisits.has(type)){
  calendarVisits.add(type);
  const originalStatus=await modal.getByLabel('Status',{exact:true}).inputValue();
  await page.evaluate(()=>{if(!window.devCalendarWrapped){const original=HTMLInputElement.prototype.showPicker;HTMLInputElement.prototype.showPicker=function(){original.call(this);window.devCalendarOpens=(window.devCalendarOpens||0)+1;};window.devCalendarWrapped=true;}});
  for(const label of ['Due Date','Completed Date']){
   const before=await page.evaluate(()=>window.devCalendarOpens||0);
   const manual=modal.getByLabel(label,{exact:true});const original=await manual.inputValue();
   await manual.click();
   assert.equal(await page.evaluate(()=>window.devCalendarOpens),before+1,`${type} ${label} popup`);
   await page.keyboard.press('Escape');await modal.waitFor();
   const native=modal.getByLabel('Select '+label+' from calendar',{exact:true});
   await native.fill('2028-02-29');
   await page.waitForFunction(id=>document.getElementById(id)?.value==='29/02/2028',await manual.getAttribute('id'));
   assert.equal(await manual.inputValue(),'29/02/2028');
   assert.equal(await modal.getByLabel('Status',{exact:true}).inputValue(),originalStatus);
   await native.fill(original?original.split('/').reverse().join('-'):'');
   await page.waitForFunction(({id,value})=>document.getElementById(id)?.value===value,{id:await manual.getAttribute('id'),value:original});
   assert.equal(await manual.inputValue(),original);
  }
 }
 await modal.getByLabel('Status',{exact:true}).selectOption(status);
 if(completed)await modal.getByLabel('Completed Date',{exact:true}).fill(completed);
 if(responsible)await modal.getByLabel('Responsible Person',{exact:true}).selectOption(responsible);
 await modal.getByRole('button',{name:'Save stage',exact:true}).click();await modal.waitFor({state:'hidden'});
 await (await taskRow(page,name)).getByText(status,{exact:true}).first().waitFor();
 if(completed){
  const savedRow=await taskRow(page,name);
  await savedRow.getByRole('cell').nth(Object.keys(labels).indexOf(type)+2).getByText(status,{exact:true}).waitFor();
  await savedRow.getByRole('button',{name:`Edit ${labels[type]} for ${name}`,exact:true}).click();
  const reopened=page.getByRole('dialog',{name:'Edit '+labels[type],exact:true});
  assert.equal(await reopened.getByLabel('Due Date',{exact:true}).inputValue(),'12/12/2026');
  assert.equal(await reopened.getByLabel('Completed Date',{exact:true}).inputValue(),completed);
  await reopened.getByRole('button',{name:'Close',exact:true}).click();await reopened.waitFor({state:'hidden'});
 }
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
  await owner.page.getByRole('button',{name:'Add Item',exact:true}).waitFor();
  assert.equal(await owner.page.getByRole('heading',{name:'Dev Tracker',exact:true}).count(),0);
  assert.equal(await owner.page.getByText('Track development tasks, testing, approvals and final delivery.',{exact:true}).count(),0);
  const views=owner.page.getByLabel('Task views',{exact:true});
  assert.deepEqual((await views.getByRole('button').allTextContents()).map(text=>text.split(' (')[0]),['All','In Progress','Completed','Pending']);
  if(width>=1200){
   const inputs=await Promise.all(['Search task name','Developer','Overall task status','Due date from','Due date to'].map(label=>owner.page.getByLabel(label,{exact:true}).boundingBox()));
   assert(inputs.every(box=>Math.abs(box.y-inputs[0].y)<2),'desktop filters must share one row');
  }
  calendarVisits.clear();
  if(width<1024)await owner.page.getByRole('button',{name:'Open menu',exact:true}).click();
  const nav=owner.page.getByRole('navigation');
  const active=nav.getByRole('link',{name:'Dev Tracker',exact:true});await active.waitFor();assert.equal(await active.getAttribute('aria-current'),'page');
  const menu=await nav.getByRole('link').allTextContents();assert.equal(menu[menu.findIndex(value=>value.includes('Daily Update'))+1].trim(),'Dev Tracker');
  await active.click();
  await owner.page.getByRole('button',{name:'Add Item',exact:true}).click();
  const create=owner.page.getByRole('dialog',{name:'Add development task',exact:true});
  await create.getByLabel('Task Name',{exact:true}).fill(name);
  await create.getByLabel('Description',{exact:true}).fill('Synthetic end-to-end development delivery');
  const assigned=create.getByRole('textbox',{name:'Assigned Developer / Responsible Person',exact:true});
  assert.equal(await assigned.getAttribute('list'),null);
  assert.equal(await create.getByRole('combobox',{name:'Assigned Developer / Responsible Person',exact:true}).count(),0);
  await assigned.fill('  Vijay - external contractor  ');
  for(const label of Object.values(labels))await create.getByLabel(label+' Due Date',{exact:true}).fill('12/12/2026');
  await create.getByRole('button',{name:'Save task',exact:true}).click();await create.waitFor({state:'hidden'});
  await taskRow(owner.page,name);
  const developer=owner.page.getByRole('textbox',{name:'Developer',exact:true});
  assert.equal(await developer.getAttribute('list'),null);
  await developer.fill('vIjAy');await taskRow(owner.page,name);
  await developer.fill('No such person');await owner.page.getByText('No development tasks match these filters.',{exact:true}).waitFor();
  await developer.fill('CONTRACTOR');await taskRow(owner.page,name);
  await developer.fill('');await taskRow(owner.page,name);
  await stage(owner,name,'development','In Progress',undefined,seed.userIds[1]);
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
  if(width>=1200){assert.equal(await owner.page.getByRole('table').evaluate(table=>table.parentElement.scrollWidth<=table.parentElement.clientWidth),true,'all desktop columns fit');const height=(await completed.boundingBox()).height;assert(height<=110,'task rows should be substantially shorter than the previous 154px');console.log('Compact desktop row height:',height);}
  await completed.getByRole('cell').nth(1).getByText('Completed',{exact:true}).waitFor();
  const details=await owner.context.request.get(api+'/dev-tracker/'+saved.id,{headers:owner.headers});assert.equal(details.status(),200);saved=(await details.json()).data;
  assert.equal(saved.developer_name,'  Vijay - external contractor  ');assert.equal(saved.developer_id,null);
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
  // Display-only multi-row fixtures: do not create or alter stored tasks.
  const densityRoute=url=>url.pathname==='/api/v1/dev-tracker';
  await owner.page.route(densityRoute,async route=>{
   const response=await route.fetch({url:api+'/dev-tracker'});const body=await response.json();
   body.data.items=Array.from({length:4},(_,index)=>({...saved,id:'layout-'+index,name:'Compact task with five stages '+(index+1),developer_name:'External developer',stages:saved.stages.map((stage,i)=>({...stage,comment_count:i+1}))}));
   body.data.total=4;await route.fulfill({response,json:body});
  });
  await owner.page.reload();await owner.page.locator('tbody tr').nth(3).waitFor();
  const geometry=await owner.page.locator('tbody').evaluate(body=>{
   const rows=[...body.querySelectorAll('tr')];
   return rows.map((row,index)=>{
    const bounds=row.getBoundingClientRect();const next=rows[index+1]?.getBoundingClientRect();
    const cells=[...row.querySelectorAll('td')];
    const fits=cells.every(cell=>[...cell.querySelectorAll('button,p,span')].every(node=>{
     const box=node.getBoundingClientRect();const parent=cell.getBoundingClientRect();
     return box.top>=parent.top&&box.bottom<=parent.bottom&&box.left>=parent.left&&box.right<=parent.right&&node.scrollWidth<=node.clientWidth+1;
    }));
    return {height:bounds.height,nonoverlapping:!next||bounds.bottom<=next.top,fits};
   });
  });
  assert.equal(geometry.length,4);assert(geometry.every(row=>row.height<=110&&row.nonoverlapping&&row.fits),JSON.stringify(geometry));
  assert.equal(await owner.page.getByRole('button',{name:/comments for Compact task/}).count(),20);
  assert.equal(await owner.page.getByRole('button',{name:/Edit .* for Compact task/}).count(),20);
  await owner.page.getByRole('table').evaluate(table=>{table.parentElement.scrollLeft=0;});
  await owner.page.screenshot({path:fileURLToPath(new URL('../frontend/node_modules/.cache/dev-tracker-density-'+width+'.png',import.meta.url)),fullPage:true});
  console.log('Four full rows at '+width+'px:',JSON.stringify(geometry));
  await owner.page.unroute(densityRoute);await owner.page.reload();await taskRow(owner.page,name);
  const bankResponse=await owner.context.request.post(api+'/daily-operations/bank-options',{headers:owner.headers,data:{name:'UI update bank'}});
  assert.equal(bankResponse.status(),200,await bankResponse.text());const bank=(await bankResponse.json()).data;
  const dailyName='Rejected navigation '+width;
  let original;
  for(let index=0;index<21;index++){
   const response=await owner.context.request.post(api+'/daily-operations/follow-ups',{headers:owner.headers,data:{date:'2026-12-12',remarks_date:'2026-12-12',customer_name:dailyName+' '+String(index).padStart(2,'0'),customer_number:'9700'+String(width).padStart(4,'0')+String(index).padStart(2,'0'),loan_type:'Personal Loan',banks:[{option_id:bank.id,name:bank.name}],status:index===0?'NEXT FOLLOW UP':'REJECTED',next_action:'Call customer',due_date:index===0?'2026-12-13':null,remarks:index===0?'Original Daily comment':'Other rejected history',rejection_reason:index===0?'':'Preserved rejection reason'}});
   assert.equal(response.status(),200,await response.text());if(index===0)original=(await response.json()).data;
  }
  await owner.page.goto(origin+'/daily-operations/follow-ups');
  const dailyTabs=owner.page.getByRole('navigation',{name:'Daily Update tabs',exact:true});await dailyTabs.waitFor();
  assert.equal(await dailyTabs.getByRole('link',{name:'Rejected',exact:true}).count(),0);
  const rejection=owner.page.getByRole('button',{name:'Rejected',exact:true});
  assert.match(await rejection.evaluate(node=>node.previousElementSibling.textContent),/Top-up/);
  assert.match(await rejection.evaluate(node=>node.nextElementSibling.textContent),/Add record/);
  let dailyRow=await taskRow(owner.page,dailyName+' 00');await dailyRow.getByRole('button',{name:'Edit',exact:true}).click();
  const edit=owner.page.getByRole('dialog',{name:'Edit record',exact:true});
  await edit.getByLabel('Follow-up status',{exact:true}).selectOption('REJECTED');
  await edit.getByLabel('Rejection reason',{exact:true}).fill('Preserved rejection reason');
  await edit.getByLabel("Today's case status / remarks",{exact:true}).fill('Rejection comment remains in history');
  await edit.getByRole('button',{name:'Save changes',exact:true}).click();await edit.waitFor({state:'hidden'});
  await rejection.click();await owner.page.getByRole('heading',{name:'Rejected',exact:true}).waitFor();
  assert.equal(await dailyTabs.getByRole('link',{name:'Daily Follow-up Data',exact:true}).getAttribute('aria-current'),'page');
  dailyRow=await taskRow(owner.page,dailyName+' 00');await dailyRow.getByText('Preserved rejection reason',{exact:true}).waitFor();
  await dailyRow.getByRole('button',{name:'History',exact:true}).click();
  const dailyHistory=owner.page.getByRole('dialog',{name:'Record history',exact:true});
  await dailyHistory.getByLabel('Comment History').getByText('Original Daily comment',{exact:true}).waitFor();
  await dailyHistory.getByLabel('Comment History').getByText('Rejection comment remains in history',{exact:true}).waitFor();
  await dailyHistory.getByRole('button',{name:'Close',exact:true}).click();
  await owner.page.getByLabel('Search',{exact:true}).fill('no match in rejected');await owner.page.getByText(/No records match these filters/).waitFor();
  // Exercise existing phone search; standalone name-search projection has a
  // separately documented pre-existing backend limitation.
  const dailyPhonePrefix='9700'+String(width).padStart(4,'0');
  await owner.page.getByLabel('Search',{exact:true}).fill(dailyPhonePrefix);await taskRow(owner.page,dailyName+' 00');
  await owner.page.getByText('More filters',{exact:true}).click();
  await owner.page.getByLabel('Bank / NBFC',{exact:true}).fill(bank.name);
  await owner.page.getByLabel('Status',{exact:true}).selectOption('REJECTED');
  await owner.page.getByRole('combobox').filter({has:owner.page.getByRole('option',{name:'200 / page',exact:true})}).selectOption('20');
  await owner.page.getByText('Showing 1 to 20 of 21 items',{exact:true}).waitFor();
  await owner.page.getByRole('button',{name:'Next page',exact:true}).click();
  await owner.page.getByText('Showing 21 to 21 of 21 items',{exact:true}).waitFor();
  assert.equal(await owner.page.getByLabel('Search',{exact:true}).inputValue(),dailyPhonePrefix);
  assert.equal(await owner.page.getByLabel('Bank / NBFC',{exact:true}).inputValue(),bank.name);
  const afterResponse=await owner.context.request.get(api+'/daily-operations/follow-ups/'+original.id,{headers:owner.headers});
  assert.equal(afterResponse.status(),200);const after=(await afterResponse.json()).data;
  assert.equal(after.id,original.id);assert.equal(after.rejection_reason,'Preserved rejection reason');assert(after.history.length>original.history.length);
  assert.equal(await owner.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await owner.context.unrouteAll({behavior:'wait'});await owner.context.close();
  const worker=await login(1,width);await worker.page.goto(origin+'/dev-tracker');await taskRow(worker.page,name);
  assert.equal(await worker.page.getByRole('button',{name:`Edit Developer Approval for ${name}`,exact:true}).count(),0);
  assert.equal(await worker.page.getByRole('button',{name:`Edit Owner Approval for ${name}`,exact:true}).count(),0);
  for(const type of ['developer_approval','owner_approval']){
   const denied=await worker.context.request.patch(api+'/dev-tracker/'+saved.id+'/stages/'+type,{headers:worker.headers,data:{status:'Approved',completed_date:'2026-12-12',version:saved.stages.find(stage=>stage.type===type).version}});assert.equal(denied.status(),403);
  }
  await worker.page.reload();await taskRow(worker.page,name);assert.equal(await worker.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await worker.context.unrouteAll({behavior:'wait'});await worker.context.close();
  console.log(`PASS ${width}px: real task + five stages, latest-first comments, separate reviewer/owner approvals, completed dates, refresh/relogin, exports, backend denials, typed names/name filters and existing Rejected workflow/history/search/pagination`);
 }
}finally{for(const context of contexts)await context.close().catch(()=>{});await browser.close();}
