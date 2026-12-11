import assert from "node:assert/strict";
import { chromium } from "../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs";
const seed=JSON.parse(process.env.AFS_INTAKE_SEED);
const origin="http://127.0.0.1:18792",api="http://127.0.0.1:18791/api/v1";
const browser=await chromium.launch({executablePath:"C:/Program Files/Google/Chrome/Application/chrome.exe",headless:true});
let active;
async function context(mobile,width){
 const ctx=await browser.newContext({viewport:{width,height:1000}});
 await ctx.route("**/api/v1/**",async route=>{const url=new URL(route.request().url());await route.fulfill({response:await route.fetch({url:"http://127.0.0.1:18791"+url.pathname+url.search})});});
 await ctx.route("**/test-storage/**",async route=>{const url=new URL(route.request().url());await route.fulfill({response:await route.fetch({url:"http://127.0.0.1:18791"+url.pathname})});});
 const login=await ctx.request.post(api+"/auth/login",{data:{mobile,password:"InitialPass1!"}});assert.equal(login.status(),200);
 const auth=(await login.json()).data;
 await ctx.addInitScript(token=>{if(!localStorage.getItem("afs_refresh_token"))localStorage.setItem("afs_refresh_token",token);},auth.refresh_token);
 ctx.testAuth=auth;return ctx;
}
try{
 for(const width of [390,768,1366]){
  const owner=await context(seed.ownerMobile,width),page=await owner.newPage();active=page;
  const errors=[];page.on("pageerror",e=>errors.push(e.message));page.on("response",async r=>{if(r.status()>=400)console.log("HTTP",r.status(),r.url(),(await r.text()).slice(0,600));});
  for(const submitted of [true,false]){
   const name=`Browser Customer ${width} ${submitted?"submitted":"draft"}`;
   await page.goto(origin+"/leads/document-collection");
   await page.getByRole("link",{name:"Create Lead",exact:true}).waitFor();
   await page.getByRole("button",{name:"+ Add Customer",exact:true}).click();
   const modal=page.getByRole("dialog",{name:"Add Customer",exact:true});
   await modal.getByRole("button",{name:new RegExp(submitted?"Personal Loan":"Business Loan")}).click();
   await modal.getByLabel("Customer mobile",{exact:true}).fill(`98${String(width).padStart(4,"0")}${submitted?"1001":"1002"}`);
   await modal.getByLabel("Assign to",{exact:true}).selectOption(seed.employeeId);
   await modal.getByLabel(/^Loan Amount/).fill("50000");
   await modal.getByLabel("Full Name",{exact:true}).fill(name);
   const created=page.waitForResponse(r=>r.url().endsWith("/staff-customer-intake")&&r.request().method()==="POST");
   await modal.getByRole("button",{name:"Save Draft",exact:true}).click();
   const response=await created;assert.equal(response.status(),200,await response.text());
   const app=(await response.json()).data;
   const details=page.getByRole("dialog",{name:"Application details",exact:true});
   await details.getByText("Application status: Draft",{exact:true}).waitFor();
   if(submitted){
    const upload=page.waitForResponse(r=>r.url().endsWith(`/applications/${app.id}/documents`)&&r.request().method()==="POST");
    await details.locator('input[type="file"]').first().setInputFiles({name:`proof-${width}.pdf`,mimeType:"application/pdf",buffer:Buffer.from("%PDF-1.4\nlocal proof\n%%EOF")});
    const uploaded=await upload;assert.equal(uploaded.status(),200,await uploaded.text());
    await details.getByText(`proof-${width}.pdf`,{exact:true}).waitFor();
    assert.equal(await details.getByText("Application status: Draft",{exact:true}).count(),1);
    const preview=await details.getByRole("link",{name:"Preview",exact:true}).first().getAttribute("href");
    const bytes=await owner.request.get(preview.replace("18792","18791"));assert.equal(bytes.status(),200);assert.match(await bytes.text(),/local proof/);
    await details.getByRole("button",{name:"Mark as Submitted",exact:true}).click();
    await page.getByRole("dialog",{name:"Mark as Submitted?",exact:true}).getByRole("button",{name:"Mark as Submitted",exact:true}).click();
    await details.getByText("Application status: Submitted",{exact:true}).waitFor();
   }
   await details.getByRole("button",{name:"Move to Daily Update",exact:true}).click();
   await page.getByRole("dialog",{name:"Move to Daily Update?",exact:true}).getByRole("button",{name:"Move to Daily Update",exact:true}).click();
   await details.waitFor({state:"hidden"});
   assert.equal(await page.locator("tr[data-customer-group]").filter({hasText:name}).count(),0);
   await page.goto(origin+"/daily-operations/follow-ups");
   const row=page.getByRole("row").filter({hasText:name});await row.waitFor();
   await row.getByRole("button",{name:"View",exact:true}).click();
   const view=page.getByRole("dialog",{name:"Application details",exact:true});
   await view.getByText(`Application status: ${submitted?"Submitted":"Draft"}`,{exact:true}).waitFor();
   if(submitted)await view.getByText(`proof-${width}.pdf`,{exact:true}).waitFor();
   await page.keyboard.press("Escape");
   await row.getByRole("button",{name:"Edit",exact:true}).click();
   const edit=page.getByRole("dialog",{name:"Edit record",exact:true});
   await edit.getByRole("heading",{name:"Linked application details and documents"}).waitFor();
   await edit.getByLabel("Today's case status / remarks",{exact:true}).fill(`Reviewed at ${width}`);
   await edit.getByLabel("Bank / NBFC",{exact:true}).click();
   await edit.getByRole("group",{name:"Available banks / NBFCs"}).getByRole("checkbox").first().check();
   if(submitted)await edit.getByText(`proof-${width}.pdf`,{exact:true}).waitFor();
   await edit.getByRole("button",{name:"Save changes",exact:true}).click();
   await edit.waitFor({state:"hidden",timeout:8000}).catch(async e=>{console.log("Invalid controls",await edit.locator("input,select,textarea").evaluateAll(nodes=>nodes.filter(n=>!n.checkValidity()).map(n=>({name:n.name,value:n.value,message:n.validationMessage,html:n.outerHTML}))));console.log("Edit text",await edit.innerText());throw e;});
   await row.getByText(`Reviewed at ${width}`,{exact:true}).waitFor();
  }
  const staff=await context(seed.employeeMobile,width);
  const transferApps=[];
  for(const status of ["draft","submitted"]){
   const response=await staff.request.post(api+"/staff-customer-intake",{headers:{Authorization:`Bearer ${staff.testAuth.access_token}`},data:{mobile:`97${String(width).padStart(4,"0")}${status==="draft"?"2001":"2002"}`,product_id:seed.businessProductId,assign_to_self:true,request_key:crypto.randomUUID(),form_data:{loan_amount:60000},profile:{full_name:`Transfer ${width} ${status}`}}});
   assert.equal(response.status(),200,await response.text());const app=(await response.json()).data;
   if(status==="submitted"){const result=await owner.request.post(api+`/applications/${app.id}/staff-submit`,{headers:{Authorization:`Bearer ${owner.testAuth.access_token}`}});assert.equal(result.status(),200,await result.text());}
   transferApps.push({...app,status});
  }
  const staffPage=await staff.newPage();active=staffPage;
  await staffPage.goto(origin+"/leads/document-collection");
  for(const app of transferApps)await staffPage.getByRole("checkbox",{name:`Select ${app.application_code} for transfer`,exact:true}).check();
  await staffPage.getByRole("button",{name:"Bulk Transfer (2)",exact:true}).click();
  const transferDialog=staffPage.getByRole("dialog",{name:"Transfer Leads / Customers"});
  await transferDialog.locator("select").selectOption(seed.destinationId);
  await transferDialog.getByLabel("I confirm this transfer and the selected destination.",{exact:true}).check();
  await transferDialog.getByRole("button",{name:"Confirm Transfer",exact:true}).click();
  await transferDialog.waitFor({state:"hidden"});
  for(const app of transferApps){
   const read=await owner.request.get(api+`/applications/${app.id}`,{headers:{Authorization:`Bearer ${owner.testAuth.access_token}`}});
   assert.equal(read.status(),200);const after=(await read.json()).data;assert.equal(after.status,app.status);assert.equal(after.assigned_to,seed.destinationId);
  }
  await staff.close();active=page;
  assert.deepEqual(errors,[]);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  console.log(`PASS ${width}px: existing product forms → Draft → upload/retrieve → explicit submit or Draft move → Daily View/Edit`);
  await owner.close();
 }
}catch(error){console.error("Failed route",active?.url());await active?.screenshot({path:"frontend/node_modules/.cache/intake-move-failure.png",fullPage:true}).catch(()=>{});throw error;}finally{await browser.close();}
