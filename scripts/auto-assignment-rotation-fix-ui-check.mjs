import assert from "node:assert/strict";
import { chromium } from "../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs";
const seed=JSON.parse(process.env.AFS_ROTATION_FIX_SEED);
const origin="http://127.0.0.1:18792",api="http://127.0.0.1:18791/api/v1";
const browser=await chromium.launch({executablePath:"C:/Program Files/Google/Chrome/Application/chrome.exe",headless:true});
let active;
try{
 for(const [index,width] of [390,768,1366].entries()){
  const ctx=await browser.newContext({viewport:{width,height:1000}});
  await ctx.route("**/api/v1/**",async route=>{const url=new URL(route.request().url());await route.fulfill({response:await route.fetch({url:"http://127.0.0.1:18791"+url.pathname+url.search})});});
  const login=await ctx.request.post(api+"/auth/login",{data:{mobile:seed.ownerMobile,password:"InitialPass1!"}});assert.equal(login.status(),200);
  const auth=(await login.json()).data;
  await ctx.addInitScript(token=>{if(!localStorage.getItem("afs_refresh_token"))localStorage.setItem("afs_refresh_token",token);},auth.refresh_token);
  const page=await ctx.newPage();active=page;const errors=[];page.on("pageerror",e=>errors.push(e.message));
  for(const [path,records] of [["/leads",seed.fresh],["/leads/document-collection",seed.documents]]){
   await page.goto(origin+path);
   for(const record of records){
    const row=page.getByRole("row").filter({hasText:record.name});
    await row.waitFor();assert.equal(await row.count(),1);
    assert.equal(await row.getByText(record.employee,{exact:true}).count(),1);
   }
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  // The Owner leaves the assignee blank: no frontend round-robin simulation.
  await page.getByRole("button",{name:"+ Add Customer",exact:true}).click();
  const intake=page.getByRole("dialog",{name:"Add Customer",exact:true});
  await intake.getByRole("button",{name:/Rotation Personal Loan/}).click();
  await intake.getByLabel("Customer mobile",{exact:true}).fill(`981800${String(width).padStart(4,"0")}`);
  await intake.getByLabel(/^Loan Amount/).fill("70000");
  await intake.getByLabel("Full Name",{exact:true}).fill(`Browser rotation ${width}`);
  assert.equal(await intake.getByLabel("Assign to",{exact:true}).inputValue(),"");
  const pending=page.waitForResponse(r=>r.url().endsWith("/staff-customer-intake")&&r.request().method()==="POST");
  await intake.getByRole("button",{name:"Save Draft",exact:true}).click();
  const response=await pending;assert.equal(response.status(),200,await response.text());
  const created=(await response.json()).data;assert.equal(created.assigned_to,seed.pool[(7+index)%2]);
  await page.getByRole("dialog",{name:"Application details",exact:true}).waitFor();
  await page.keyboard.press("Escape");
  await page.getByRole("button",{name:"+ Add Customer",exact:true}).click();
  const manual=page.getByRole("dialog",{name:"Add Customer",exact:true});
  await manual.getByRole("button",{name:/Rotation Personal Loan/}).click();
  await manual.getByLabel("Customer mobile",{exact:true}).fill(`981900${String(width).padStart(4,"0")}`);
  await manual.getByLabel(/^Loan Amount/).fill("70000");
  await manual.getByLabel("Full Name",{exact:true}).fill(`Manual rotation ${width}`);
  await manual.getByLabel("Assign to",{exact:true}).selectOption(seed.pool[0]);
  const manualPending=page.waitForResponse(r=>r.url().endsWith("/staff-customer-intake")&&r.request().method()==="POST");
  await manual.getByRole("button",{name:"Save Draft",exact:true}).click();
  const manualResponse=await manualPending;assert.equal(manualResponse.status(),200,await manualResponse.text());
  assert.equal((await manualResponse.json()).data.assigned_to,seed.pool[0]);
  await page.getByRole("dialog",{name:"Application details",exact:true}).waitFor();
  await page.keyboard.press("Escape");
  await page.goto(origin+"/settings/auto-assignment");
  const enabled=page.getByRole("checkbox",{name:"Enable automatic assignment",exact:true});await enabled.waitFor();
  for(const value of [false,true]){
   await enabled.setChecked(value);
   const saved=page.waitForResponse(r=>r.url().endsWith("/leads/auto-assignment")&&r.request().method()==="PUT");
   await page.getByRole("button",{name:"Save settings",exact:true}).click();
   const result=await saved;assert.equal(result.status(),200);
   const data=(await result.json()).data;assert.equal(data.enabled,value);assert.deepEqual(data.employee_ids,seed.pool);
   await page.waitForFunction(()=>{const button=[...document.querySelectorAll("button")].find(node=>node.textContent.trim()==="Save settings");return button && !button.disabled;});
   assert.equal(await enabled.isChecked(),value);
  }
  for(const [employeeIndex,expected] of [[0,[seed.pool[1],seed.pool[0]]],[1,seed.pool]]){
   const selection=page.getByRole("checkbox",{name:new RegExp(`^${seed.poolNames[employeeIndex]}`)});
   await selection.setChecked(false);await selection.setChecked(true);
   const saving=page.waitForResponse(r=>r.url().endsWith("/leads/auto-assignment")&&r.request().method()==="PUT");
   await page.getByRole("button",{name:"Save settings",exact:true}).click();
   const saved=await saving;assert.equal(saved.status(),200);assert.deepEqual((await saved.json()).data.employee_ids,expected);
   await page.waitForFunction(()=>{const button=[...document.querySelectorAll("button")].find(node=>node.textContent.trim()==="Save settings");return button && !button.disabled;});
  }
  const reviewLink=page.getByRole("link",{name:`Open lead ${seed.reviewId}`,exact:true});
  await reviewLink.waitFor();
  await reviewLink.locator("..").getByRole("button",{name:"Preview retry",exact:true}).click();
  const review=page.getByRole("dialog",{name:"Confirm unassigned intake retry",exact:true});
  await review.waitFor();
  await review.getByRole("button",{name:"Cancel",exact:true}).click();
  assert.deepEqual(errors,[]);
  console.log(`PASS ${width}px: seven persisted Fresh owners + seven Document Collection owners, automatic Add Customer, settings pause/resume, selection order, manual Add Customer, historical review preview/cancel`);
  await ctx.close();
 }
}catch(e){console.error("Failed route",active?.url());await active?.screenshot({path:"frontend/node_modules/.cache/rotation-fix-failure.png",fullPage:true}).catch(()=>{});throw e;}finally{await browser.close();}
