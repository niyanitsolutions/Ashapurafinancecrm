// Real local API + MongoDB fixture. Never substitute API response data.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin=`http://127.0.0.1:${process.env.AFS_TABLE_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_TABLE_API_PORT}`;
const size=Number(process.env.AFS_TABLE_SIZE);
assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/);assert.match(api,/^http:\/\/127\.0\.0\.1:\d+$/);
const output='frontend/node_modules/.cache/table-performance/browser';await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results=[];
const pages=[['collection','/leads/document-collection','/leads/document-collection/grouped'],...['normal','reeligible','disburse','topup'].map(w=>[w,`/daily-operations/follow-ups?workflow=${w}`,'/daily-operations/follow-ups']),['rejected','/daily-operations/rejected','/daily-operations/follow-ups'],...['progress','sessions','issues'].map(a=>[a,`/daily-operations/${a}`,`/daily-operations/${a}`]),['transferred','/daily-operations/transferred','/leads/employee-transfers']];
try{
 const roles=[['owner','9000000001','OwnerPass1!'],...JSON.parse(process.env.AFS_TABLE_EMPLOYEES).map((m,i)=>[`employee-${i+1}`,m,'InitialPass1!'])].filter(([role])=>!process.env.AFS_TABLE_BROWSER_ROLES||process.env.AFS_TABLE_BROWSER_ROLES.split(',').includes(role));
 for(const [role,mobile,password] of roles){
  const context=await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'});
  const errors=[];const calls=[];
  const login=await context.request.post(api+'/api/v1/auth/login',{data:{mobile,password}});assert.equal(login.status(),200);
  const token=(await login.json()).data.refresh_token;
  await context.addInitScript(token=>{
   if(!localStorage.getItem('afs_refresh_token'))localStorage.setItem('afs_refresh_token',token);
   window.__tableParsing=[];
   const original=Response.prototype.json;
   Response.prototype.json=async function(){const start=performance.now();try{return await original.call(this);}finally{window.__tableParsing.push({url:this.url,start,end:performance.now()});}};
  },token);
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  const startedRequests=new Map();
  page.on('request',request=>startedRequests.set(request,performance.now()));
  page.on('response',response=>{
   const request=response.request();const url=new URL(response.url());
   if(url.pathname.startsWith('/api/v1/'))calls.push({path:url.pathname,query:url.search,ms:Math.round(performance.now()-(startedRequests.get(request)||performance.now())),status:response.status()});
  });
  const cdp=await context.newCDPSession(page);await cdp.send('Network.enable');
  async function visible(endpoint,started,responsePromise){
   const response=await responsePromise;assert.equal(response.status(),200,endpoint);
   const body=await response.json();const populated=body.data.items.length>0;
   if(populated)await page.waitForFunction(()=>[...document.querySelectorAll('tbody tr')].some(row=>row.querySelectorAll('td').length>1),{},{timeout:120000});
   else await page.waitForFunction(()=>!/Loading (records|customers|transfers)/.test(document.body.innerText),{},{timeout:120000});
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   const paintedMs=await page.evaluate(start=>performance.now()-start,started);
   const timing=await page.evaluate(endpoint=>{
    const read=performance.getEntriesByType('resource').filter(r=>new URL(r.name).pathname==='/api/v1'+endpoint).at(-1);
    const parse=window.__tableParsing.filter(r=>{try{return new URL(r.url).pathname==='/api/v1'+endpoint;}catch{return false;}}).at(-1);
    return {requestStart:read?.startTime,responseStart:read?.responseStart,responseEnd:read?.responseEnd,parseStart:parse?.start,parseEnd:parse?.end};
   },endpoint);
   return {paintedMs:Math.round(paintedMs),realRows:populated,rows:body.data.items.length,total:body.data.total,payloadBytes:(await response.body()).length,timing,within_3s:paintedMs<=3000};
  }
  for(const [name,path,endpoint] of pages.filter(([name])=>!process.env.AFS_TABLE_BROWSER_PAGES||process.env.AFS_TABLE_BROWSER_PAGES.split(',').includes(name))){
   for(const sample of ['cold-navigation','warm-navigation']){
    if(sample==='cold-navigation')await cdp.send('Network.clearBrowserCache');
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1'+endpoint&&r.request().method()==='GET',{timeout:120000});
    await page.goto(origin+path,{waitUntil:'domcontentloaded',timeout:120000});
    const measured=await visible(endpoint,0,response);
    results.push({size,role,page:name,sample,...measured});
    await writeFile(`${output}/${size}.json`,JSON.stringify(results,null,2));
    // Secondary requests are part of the real UI; let them finish before the next sample.
    await page.waitForLoadState('networkidle',{timeout:120000});
   }
   const search=page.getByRole('searchbox').first();const dailySearch=page.getByLabel('Search',{exact:true}).first();
   const field=name==='sessions'?page.getByLabel('Employee name',{exact:true}):name==='transferred'?page.getByLabel('Search lead code, customer or permitted mobile'):await search.count()?search:dailySearch;
   if(await field.count()){
    const term=name==='sessions'?'Team':'Synthetic';
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1'+endpoint&&new URL(r.url()).searchParams.get(name==='sessions'?'employee_name':'search')===term,{timeout:120000});
    const started=await page.evaluate(()=>performance.now());await field.fill(term);
    results.push({size,role,page:name,sample:'search',...await visible(endpoint,started,response)});
    await page.waitForLoadState('networkidle',{timeout:120000});
   }
   if(name==='collection'){
    await page.getByLabel('Application status',{exact:true}).selectOption('draft');
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1'+endpoint&&new URL(r.url()).searchParams.get('application_status')==='draft',{timeout:120000});
    const started=await page.evaluate(()=>performance.now());await page.getByRole('button',{name:'Apply Filters',exact:true}).click();
    results.push({size,role,page:name,sample:'filter',...await visible(endpoint,started,response)});
    await page.waitForLoadState('networkidle',{timeout:120000});
   }else if(name!=='transferred'){
    const details=page.locator('summary').filter({hasText:'More filters'});await details.click();
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1'+endpoint&&new URL(r.url()).searchParams.has('date_from'),{timeout:120000});
    const started=await page.evaluate(()=>performance.now());await page.getByLabel('From date',{exact:true}).fill('01/01/2026');await page.getByLabel('From date',{exact:true}).press('Tab');
    results.push({size,role,page:name,sample:'filter',...await visible(endpoint,started,response)});await details.click();await page.waitForLoadState('networkidle',{timeout:120000});
   }else{
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1'+endpoint&&new URL(r.url()).searchParams.get('status')==='accepted',{timeout:120000});
    const started=await page.evaluate(()=>performance.now());await page.getByRole('combobox',{name:/^Status/}).selectOption('accepted');results.push({size,role,page:name,sample:'filter',...await visible(endpoint,started,response)});await page.waitForLoadState('networkidle',{timeout:120000});
   }
   // Page controls remain the original workflow, not direct URL shortcuts.
   const next=page.getByRole('button',{name:'Next page',exact:true}).first();
   if(await next.count()&&await next.isEnabled()){
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1'+endpoint&&new URL(r.url()).searchParams.get('page')==='2',{timeout:120000});
    const started=await page.evaluate(()=>performance.now());await next.click();
    results.push({size,role,page:name,sample:'pagination',...await visible(endpoint,started,response)});
    await page.waitForLoadState('networkidle',{timeout:120000});
   }else results.push({size,role,page:name,sample:'pagination',notApplicable:'This filtered cohort has only one page.'});
   await writeFile(`${output}/${size}.json`,JSON.stringify(results,null,2));
   if(['normal','reeligible','disburse','topup'].includes(name)){
    const labels={normal:'Daily Follow-up Data',reeligible:'Re-Eligible',disburse:'Disburse',topup:'Top-up'};
    for(const [sample,target] of [['tab-switch',name==='normal'?'reeligible':'normal'],['repeat-SPA-navigation',name]]){
     const started=await page.evaluate(()=>performance.now());
     await page.getByRole('button',{name:labels[target],exact:true}).click();
     await page.waitForFunction(()=>!/Loading records/.test(document.body.innerText)&&!!document.querySelector('tbody tr'),{},{timeout:120000});
     await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
     results.push({size,role,page:name,sample,target,paintedMs:Math.round(await page.evaluate(start=>performance.now()-start,started))});
     await page.waitForLoadState('networkidle',{timeout:120000});
    }
   }
  }
  // Import has no initial records endpoint. Measure a real validation preview, without confirming writes.
  await page.goto(origin+'/daily-operations/transfers',{waitUntil:'networkidle',timeout:120000});
  await page.getByLabel('Upload CSV or XLSX').setInputFiles({name:'synthetic-issues.csv',mimeType:'text/csv',buffer:Buffer.from('DATE,INQUIRY OR ISSUE,Priority,Status\n2026-12-24,Synthetic benchmark inquiry,medium,OPEN')});
  await page.getByLabel('Destination work area').selectOption('issues');
  await page.getByLabel('Upload CSV or XLSX').setInputFiles({name:'synthetic-issues.csv',mimeType:'text/csv',buffer:Buffer.from('DATE,INQUIRY OR ISSUE,Priority,Status\n2026-12-24,Synthetic benchmark inquiry,medium,OPEN')});
  const preview=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/daily-operations/transfers/issues/preview',{timeout:120000});
  const start=await page.evaluate(()=>performance.now());await page.getByRole('button',{name:'Validate & preview'}).click();assert.equal((await preview).status(),200);await page.getByRole('region',{name:'Import preview'}).waitFor();
  results.push({size,role,page:'import',sample:'preview',paintedMs:Math.round(await page.evaluate(s=>performance.now()-s,start))});
  results.push({size,role,sample:'request-summary',calls});
  assert.deepEqual(errors,[]);assert.equal(calls.some(c=>c.status>=500),false);
  await context.close();
 }
 await writeFile(`${output}/${size}.json`,JSON.stringify(results,null,2));console.log(JSON.stringify(results));
}finally{await browser.close();}
