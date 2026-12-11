import assert from 'node:assert/strict';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const seed=JSON.parse(process.env.AFS_REDISTRIBUTION_SEED);
const origin='http://127.0.0.1:18792', api='http://127.0.0.1:18791/api/v1';
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
try {
  for (const [index,width] of [390,768,1366].entries()) {
    const context=await browser.newContext({viewport:{width,height:1000}});
    await context.route('**/api/v1/**',route=>{const url=new URL(route.request().url()); return route.continue({url:'http://127.0.0.1:18791'+url.pathname+url.search});});
    const login=await context.request.post(api+'/auth/login',{data:{mobile:seed.ownerMobile,password:'InitialPass1!'}});
    assert.equal(login.status(),200);
    const auth=(await login.json()).data;
    await context.addInitScript(token=>localStorage.setItem('afs_refresh_token',token),auth.refresh_token);
    const page=await context.newPage(); const errors=[]; page.on('pageerror',error=>errors.push(error.message));
    let writes=0; page.on('request',req=>{if(req.url().includes('/redistribution/')&&req.method()==='POST')writes++;});
    await page.goto(origin+'/settings/auto-assignment');
    const panel=page.getByRole('region',{name:'One-time Document Collection redistribution',exact:true});
    if(index===0){
      await panel.getByRole('button',{name:'Preview redistribution',exact:true}).click();
      await panel.getByText('Eligible intake',{exact:true}).waitFor();
      assert.equal(writes,0);
      await panel.getByRole('button',{name:'Review execution confirmation',exact:true}).click();
      const modal=page.getByRole('dialog',{name:'Confirm one-time redistribution',exact:true});
      assert.equal(await modal.getByRole('button',{name:'Confirm redistribution',exact:true}).isDisabled(),true);
      await modal.getByRole('button',{name:'Cancel',exact:true}).click(); assert.equal(writes,0);
      await panel.getByRole('button',{name:'Review execution confirmation',exact:true}).click();
      await modal.getByRole('checkbox').check();
      const firstBatch=page.waitForResponse(response=>response.url().endsWith('/redistribution/step')&&response.request().method()==='POST');
      await modal.getByRole('button',{name:'Confirm redistribution',exact:true}).click();
      await modal.waitFor({state:'hidden'});
      const first=await firstBatch; assert.equal(first.status(),200,await first.text());
      let run=(await first.json()).data;
      for(let i=0;i<5&&run.status!=='completed';i++){
        assert.notEqual(run.status,'failed',run.error);
        const next=page.waitForResponse(response=>response.url().endsWith('/redistribution/step')&&response.request().method()==='POST');
        await panel.getByRole('button',{name:'Continue confirmed batch',exact:true}).click();
        const response=await next; assert.equal(response.status(),200,await response.text());
        run=(await response.json()).data;
      }
      assert.equal(run.status,'completed');
    }
    await panel.getByText(/Execution: completed/).waitFor({timeout:30000});
    assert.equal(await panel.getByRole('button',{name:'Preview redistribution',exact:true}).count(),0);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    assert.deepEqual(errors,[]);
    console.log(`PASS ${width}px: Owner preview/cancel/approval, durable batch completion and one-time completion guard`);
    await context.unrouteAll({behavior:'wait'}); await context.close();
  }
} finally {await browser.close();}
