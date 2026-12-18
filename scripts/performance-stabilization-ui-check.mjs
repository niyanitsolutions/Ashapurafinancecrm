import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin=`http://127.0.0.1:${process.env.AFS_SYNC_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_SYNC_API_PORT}`;
const width=Number(process.env.AFS_SYNC_WIDTH);
const output='frontend/node_modules/.cache/performance-stabilization/browser';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
const errors=[], failures=[], measurements=[];
let page,stage='login';
try{
  await context.route('**/*',async route=>{
    const url=new URL(route.request().url());
    if(url.pathname.startsWith('/api/v1/')){
      const response=await route.fetch({url:api+url.pathname+url.search});
      if(response.status()>=500)failures.push({path:url.pathname,status:response.status()});
      return route.fulfill({response});
    }
    return url.origin===origin?route.continue():route.abort();
  });
  page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));page.on('console',message=>{if(message.type()==='error')errors.push(message.text());});
  await page.goto(origin+'/login');await page.getByRole('button',{name:'Employee',exact:true}).click();
  await page.getByLabel('Mobile number',{exact:true}).fill('9000000001');
  await page.getByLabel('Password',{exact:true}).fill('OwnerPass1!');
  await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL(url=>url.pathname!=='/login');
  for(const [path,endpoint] of [['/dashboard','/dashboard'],['/leads','/leads'],['/leads/document-collection','/leads/document-collection/grouped'],['/loan-management/cases','/loan-cases'],['/daily-operations/follow-ups','/daily-operations/follow-ups']]){
    stage=path;
    const start=performance.now();
    const responsePromise=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1'+endpoint&&response.request().method()==='GET',{timeout:30000});
    await page.goto(origin+path);
    const response=await responsePromise;
    assert.equal(response.status(),200,endpoint);
    assert.equal((await response.json()).success,true,endpoint);
    await page.waitForLoadState('networkidle');
    assert(await page.locator('main').count()||await page.getByRole('heading').count(),'Page content missing');
    measurements.push({path,ms:Math.round(performance.now()-start)});
    await page.screenshot({path:`${output}/${width}-${path.replaceAll('/','_')}.png`,fullPage:true});
  }
  assert.deepEqual(errors,[]);assert.deepEqual(failures,[]);
  const result={width,pages_loaded:measurements.length,measurements,page_errors:errors,server_errors:failures};
  await writeFile(`${output}/${width}-result.json`,JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}catch(error){if(page)await page.screenshot({path:`${output}/${width}-failure.png`,fullPage:true});console.error(JSON.stringify({stage,error:error.message}));process.exitCode=1;}
finally{await context.unrouteAll({behavior:'ignoreErrors'});await context.close();await browser.close();}
