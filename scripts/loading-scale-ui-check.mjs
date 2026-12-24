import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin=`http://127.0.0.1:${process.env.AFS_LOADING_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_LOADING_API_PORT}`;
const size=Number(process.env.AFS_LOADING_SIZE);
const directory='frontend/node_modules/.cache/loading-scale/browser';
await mkdir(directory,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results=[];
try {
  for(const [role,mobile,password] of [['owner','9000000001','OwnerPass1!'],['employee',process.env.AFS_LOADING_EMPLOYEE_MOBILE,'InitialPass1!']]) {
    const context=await browser.newContext({viewport:{width:1366,height:900},reducedMotion:'reduce'});
    const page=await context.newPage();
    const errors=[];
    let calls=[];
    let navigationStart=0;
    await context.route('**/*',async route=>{
      const url=new URL(route.request().url());
      if(url.pathname.startsWith('/api/v1/')) {
        const started=performance.now();
        const startAfterNavigationMs=navigationStart?Math.round(started-navigationStart):null;
        const response=await route.fetch({url:api+url.pathname+url.search,timeout:90000});
        calls.push({path:url.pathname,startAfterNavigationMs,ms:Math.round(performance.now()-started),status:response.status()});
        return route.fulfill({response});
      }
      return url.origin===origin?route.continue():route.abort();
    });
    page.on('pageerror',error=>errors.push(error.message));
    try {
      // Authenticate against the real isolated API, then measure direct list
      // navigation. A Dashboard landing report must not contaminate list timing.
      const login=await context.request.post(api+'/api/v1/auth/login',{data:{mobile,password}});
      assert.equal(login.status(),200);
      const tokens=(await login.json()).data;
      await context.addInitScript(token=>{
        if(!localStorage.getItem('afs_refresh_token')) localStorage.setItem('afs_refresh_token',token);
      },tokens.refresh_token);
      for(const [path,endpoint] of [['/daily-operations/follow-ups','/daily-operations/follow-ups'],['/leads/document-collection','/leads/document-collection/grouped']]) {
        for(const sample of ['first-navigation','repeat-navigation']) {
          calls=[];
          const cdp=await context.newCDPSession(page);
          await cdp.send('Performance.enable');
          const started=performance.now();
          navigationStart=started;
          let responseMs;
          const responsePromise=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1'+endpoint&&r.request().method()==='GET',{timeout:90000}).then(response=>{responseMs=performance.now()-started;return response;});
          await page.goto(origin+path);
          await page.getByRole('heading',{name:endpoint.includes('collection')?'Document Collection':'Daily Follow-up Data',exact:true}).waitFor({timeout:90000});
          const layoutMs=Math.round(performance.now()-started);
          const response=await responsePromise;
          assert.equal(response.status(),200,endpoint);
          const body=await response.json();
          assert(body.data.items.length>0,endpoint);
          await page.waitForFunction(()=>document.querySelectorAll('tbody tr:first-child td').length>1,{},{timeout:90000});
          const usefulMs=performance.now()-started;
          await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
          const paintedMs=performance.now()-started;
          const after=await cdp.send('Performance.getMetrics');
          const metric=(data,name)=>data.metrics.find(m=>m.name===name)?.value??0;
          const entry={size,role,path,sample,layoutMs,responseMs:Math.round(responseMs),usefulRowsMs:Math.round(usefulMs),paintedMs:Math.round(paintedMs),
            renderAfterResponseMs:Math.round(paintedMs-responseMs),payloadBytes:(await response.body()).length,rows:body.data.items.length,total:body.data.total,
            jsHeapBytes:metric(after,'JSHeapUsedSize'),rendererTaskDurationSeconds:metric(after,'TaskDuration')};
          await page.waitForLoadState('networkidle',{timeout:90000});
          assert.deepEqual(calls.filter(call=>call.status>=500),[], 'A background loading API failed');
          entry.calls=[...calls];
          results.push(entry);
          await cdp.detach();
        }
        if(endpoint==='/daily-operations/follow-ups') {
          await page.locator('a[href="/daily-operations/transferred"]').first().click();
          await page.waitForURL('**/daily-operations/transferred');
          await page.waitForLoadState('networkidle',{timeout:90000});
          calls=[];
          const started=performance.now();
          navigationStart=started;
          await page.locator('a[href="/daily-operations/follow-ups"]').first().click();
          await page.waitForURL('**/daily-operations/follow-ups');
          await page.waitForFunction(()=>document.querySelectorAll('tbody tr:first-child td').length>1,{},{timeout:90000});
          const usefulRowsMs=Math.round(performance.now()-started);
          await page.waitForLoadState('networkidle',{timeout:90000});
          results.push({size,role,path,sample:'SPA-return-with-existing-cache',usefulRowsMs,calls:[...calls]});
        }
        for(const width of [390,768,1366]) {
          await page.setViewportSize({width,height:900});
          assert(await page.locator('tbody tr').first().isVisible());
          await page.screenshot({path:`${directory}/${size}-${role}-${endpoint.includes('collection')?'collection':'daily'}-${width}.png`,fullPage:true});
        }
      }
      assert.deepEqual(errors,[]);
    } finally {
      await context.unrouteAll({behavior:'ignoreErrors'});
      await context.close();
    }
  }
  await writeFile(`${directory}/${size}.json`,JSON.stringify(results,null,2));
  console.log(JSON.stringify(results));
} finally {await browser.close();}
