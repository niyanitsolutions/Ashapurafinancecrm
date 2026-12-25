import assert from 'node:assert/strict';
import { mkdir,writeFile } from 'node:fs/promises';
import { chromium } from '../node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin=`http://127.0.0.1:${process.env.AFS_DASH_SIMPLE_PORT}`;
assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/);
const output='frontend/node_modules/.cache/dashboard-simplify/browser';await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results=[];let attention;
try{
 for(const [phase,role,mobile,password,widths] of [
  ['before','owner','9000000001','OwnerPass1!',[390,1440]],
  ['after','owner','9000000001','OwnerPass1!',[320,375,390,480,768,1024,1280,1440,1920]],
  ['after','employee',process.env.AFS_DASH_SIMPLE_EMPLOYEE,'InitialPass1!',[390,1440]],
 ]){
  const context=await browser.newContext({viewport:{width:1440,height:1000},reducedMotion:'reduce'});
  if(phase==='before')await context.addCookies([{name:'dashboard_baseline',value:'1',url:origin}]);
  const auth=await context.request.post(origin+'/api/v1/auth/login',{data:{mobile,password}});assert.equal(auth.status(),200);
  const token=(await auth.json()).data.refresh_token;
  await context.addInitScript(token=>{if(!localStorage.getItem('afs_refresh_token'))localStorage.setItem('afs_refresh_token',token);},token);
  const page=await context.newPage();const errors=[];page.on('pageerror',error=>errors.push(error.message));
  for(const width of widths){
   await page.setViewportSize({width,height:1000});
   const endpoint=phase==='after'?'/dashboard/overview?':'/dashboard/analytics?';
   const responsePromise=page.waitForResponse(r=>r.url().includes(endpoint));
   const start=performance.now();await page.goto(origin+'/dashboard',{waitUntil:'domcontentloaded'});
   const response=await responsePromise;assert.equal(response.status(),200);const data=(await response.json()).data;
   await page.getByRole('region',{name:'Attention required',exact:true}).waitFor();
   if(phase==='after')await page.getByRole('region',{name:'Daily Updates',exact:true}).waitFor();
   await page.getByRole('button',{name:'Refresh dashboard',exact:true}).waitFor({state:'visible'});
   const ready=page.getByRole('button',{name:'Refresh dashboard',exact:true});
   await page.waitForFunction(()=>![...document.querySelectorAll('button')].find(el=>el.textContent==='Refresh dashboard')?.disabled);
   const elapsed=Math.round(performance.now()-start);
   if(phase==='after'){
    assert.equal(await page.getByLabel('Date range',{exact:true}).count(),0);
    assert.equal(await page.locator('table').count(),0);
    for(const title of ['Applications','Loan performance','Recent activity','Employee disbursement charts'])assert.equal(await page.getByRole('region',{name:title,exact:true}).count(),0);
    for(const [section,key] of [['leads','leads_fresh'],['daily','daily_total'],['invoices','invoices_total'],['commission','commission_earned_activity']]){
     const current=data.sections[section]?.cards.find(row=>row.key===key);if(!current)continue;
     const total=data.periods.total[section].cards.find(row=>row.key===key);
     const today=data.periods.today[section].cards.find(row=>row.key===key);
     assert.ok(await page.getByLabel(`${current.label} Total: ${total.value??"Unavailable"}`,{exact:true}).count()>0);
     assert.ok(await page.getByLabel(`${current.label} This Month: ${current.value??"Unavailable"}`,{exact:true}).count()>0);
     assert.ok(await page.getByLabel(`${current.label} Today: ${today.value??"Unavailable"}`,{exact:true}).count()>0);
    }
    const normal=data.sections.daily?.cards.find(row=>row.key==='daily_total');
    if(normal){
      assert.equal((data.sections.daily.statuses??[]).reduce((sum,row)=>sum+row.count,0),normal.value);
      const chart=page.getByRole('region',{name:'Employee performance',exact:true});
      assert.equal(await chart.locator('div.relative.rounded-full span[title]').innerText(),Number(normal.value).toLocaleString('en-IN'));
      assert.ok(!(await chart.innerText()).includes('custom:'));
    }
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,`overflow ${role} ${width}`);
    if(role==='owner'){
     const html=await page.getByRole('region',{name:'Attention required',exact:true}).evaluate(node=>node.outerHTML);
     if(attention)assert.equal(html,attention,'Attention rendering or selected values changed');
     const employee=page.getByLabel('Employee',{exact:true});assert.equal(await employee.count(),1);
     const employeeBox=await employee.boundingBox(),refreshBox=await ready.boundingBox();assert.ok(employeeBox.x<refreshBox.x);
    }else{
     assert.equal(await page.getByLabel('Employee',{exact:true}).count(),0);
     assert.equal(data.sections.commission,undefined);assert.equal(data.sections.partners,undefined);
     assert.equal(data.employee_id,process.env.AFS_DASH_SIMPLE_EID);
    }
   }else if(width===1440){attention=await page.getByRole('region',{name:'Attention required',exact:true}).evaluate(node=>node.outerHTML);}
   await page.screenshot({path:`${output}/${phase}-${role}-${width}.png`,fullPage:true});
   if(width===390||width===1440)await page.screenshot({path:`${output}/${phase}-${role}-${width}-viewport.png`,fullPage:false});
   results.push({phase,role,width,initialReadyMs:elapsed,sections:Object.keys(data.sections)});
  }
  if(phase==='after'){
   await page.setViewportSize({width:1440,height:1000});
   if(role==='owner'){
    const started=performance.now();const changed=page.waitForResponse(r=>r.url().includes('/dashboard/overview?')&&r.url().includes('employee='+process.env.AFS_DASH_SIMPLE_EID));
    await page.getByLabel('Employee',{exact:true}).selectOption(process.env.AFS_DASH_SIMPLE_EID);
    assert.equal((await (await changed).json()).data.employee_id,process.env.AFS_DASH_SIMPLE_EID);
    results.push({phase,role,employeeFilterMs:Math.round(performance.now()-started)});
    await page.getByRole('region',{name:'Employee performance',exact:true}).getByRole('button').filter({hasText:'Team 0'}).first().click();
    const dialog=page.getByRole('dialog');await dialog.waitFor();
    const next=dialog.getByRole('link',{name:'Next follow-up',exact:true});
    assert.ok((await next.getAttribute('href')).includes('employee='+process.env.AFS_DASH_SIMPLE_EID));
    const linked=page.waitForResponse(r=>r.url().includes('/daily-operations/follow-ups?')&&new URL(r.url()).searchParams.get('employee')===process.env.AFS_DASH_SIMPLE_EID);
    await next.click();assert.equal((await linked).status(),200);
    await page.getByLabel('Employee name',{exact:true}).waitFor();
    await page.waitForFunction(()=>document.querySelector('input[list]')?.value?.includes('Team 0')||[...document.querySelectorAll('input')].some(input=>input.value.includes('Team 0')));
    assert.equal(new URL(page.url()).searchParams.get('employee'),process.env.AFS_DASH_SIMPLE_EID);
    await page.goBack();await page.getByLabel('Employee',{exact:true}).waitFor();
    await page.getByLabel('Employee',{exact:true}).selectOption('');
   }
   const start=performance.now();const today=page.waitForResponse(r=>r.url().includes('/dashboard/overview?range=today'));
   await page.getByRole('button',{name:'This Month',exact:true}).click();await page.getByRole('button',{name:'Today',exact:true}).click();
   const report=(await (await today).json()).data;assert.equal(report.range,'today');
   results.push({phase,role,dateFilterMs:Math.round(performance.now()-start)});
   await page.waitForFunction(()=>![...document.querySelectorAll('button')].find(el=>el.textContent==='Refresh dashboard')?.disabled);
   const refreshed=page.waitForResponse(r=>r.url().includes('/dashboard/overview?range=today'));
   await page.getByRole('button',{name:'Refresh dashboard',exact:true}).click();assert.equal((await refreshed).status(),200);
  }
  assert.deepEqual(errors,[]);await context.close();
 }
}finally{await writeFile(`${output}/results.json`,JSON.stringify(results,null,2));await browser.close();}
