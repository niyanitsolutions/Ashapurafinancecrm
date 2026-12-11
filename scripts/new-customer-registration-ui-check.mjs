import assert from "node:assert/strict";
import { chromium } from "../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs";

const origin = "http://127.0.0.1:18792";
const api = "http://127.0.0.1:18791/api/v1";
const seed = JSON.parse(process.env.AFS_NEW_REGISTRATION_SEED);
const threeFixes = process.env.AFS_THREE_CUSTOMER_BROWSER_CHECK === "1";
let activePage;
const browser = await chromium.launch({executablePath:"C:/Program Files/Google/Chrome/Application/chrome.exe",headless:true});
try {
 for (const [index,width] of [390,768,1366].entries()) {
  const context=await browser.newContext({viewport:{width,height:1000}});
  await context.route("**/api/v1/**",async route=>{const url=new URL(route.request().url());const response=await route.fetch({url:"http://127.0.0.1:18791"+url.pathname+url.search});await route.fulfill({response});});
  const page=await context.newPage();activePage=page;const errors=[];page.on("pageerror",e=>errors.push(e.message));
  const mobile=`90000000${90+index}`;const name=`Registration Applicant ${index}`;
  await page.goto(origin+"/register");
  await page.getByLabel("Mobile Number",{exact:true}).fill(mobile);
  await page.getByLabel("Create 4-Digit PIN",{exact:true}).fill("0472");
  await page.getByLabel("Confirm 4-Digit PIN",{exact:true}).fill("0472");
  await page.getByRole("button",{name:"Send OTP",exact:true}).click();
  await page.getByLabel("4-digit SMS OTP",{exact:true}).waitFor();
  const sentAt=Date.now();
  await page.getByLabel("4-digit SMS OTP",{exact:true}).fill("8621");
  await page.getByRole("button",{name:"Verify OTP",exact:true}).click();
  await page.waitForURL("**/portal/applications/new");
  assert.equal(await page.getByRole("button",{name:"Complete Registration",exact:true}).count(),0);
  assert.equal(await page.getByRole("dialog").count(),0);
  let collectionPage, collectionContext;
  async function checkCollection(status) {
    if (!threeFixes) return;
    if (!collectionContext) {
      const auth=await (await context.request.post(api+"/auth/login",{data:{mobile:seed.ownerMobile,password:"OwnerPass1!"}})).json();
      collectionContext=await browser.newContext({viewport:{width,height:1000}});
      await collectionContext.route("**/api/v1/**",async route=>{const url=new URL(route.request().url());await route.fulfill({response:await route.fetch({url:"http://127.0.0.1:18791"+url.pathname+url.search})});});
      await collectionContext.addInitScript(token=>{if(!localStorage.getItem("afs_refresh_token"))localStorage.setItem("afs_refresh_token",token);},auth.data.refresh_token);
      collectionPage=await collectionContext.newPage();
    }
    await collectionPage.goto(origin+"/leads/document-collection");
    const row=collectionPage.locator("tr[data-customer-group]").filter({hasText:mobile});
    await row.waitFor();assert.equal(await row.count(),1);
    assert.equal((await row.locator("td").nth(8).innerText()).trim(),status);
    if(status==="Not recorded") { assert.equal(await row.getByText("Name unavailable",{exact:true}).count(),1);assert.equal(await row.getByRole("link",{name:"View",exact:true}).count(),0); }
    else {
      assert.equal(await row.getByText(name,{exact:true}).count(),1);
      if(status==="Draft") { await row.getByRole("link",{name:"View",exact:true}).click();await collectionPage.getByRole("dialog").waitFor();await collectionPage.keyboard.press("Escape"); }
    }
    assert.equal(await collectionPage.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  await checkCollection("Not recorded");
  await page.getByRole("button",{name:/Personal Loan/}).click();
  await page.waitForURL(/\/portal\/applications\/[a-f0-9]{24}$/);
  const applicationId=page.url().split("/").at(-1);
  await page.getByLabel(threeFixes?/^Full Name/:"Full Name",{exact:!threeFixes}).fill(name);
  await page.getByLabel(threeFixes?/^Personal Email ID/:"Email",{exact:!threeFixes}).fill(`applicant${index}@example.com`);
  await page.getByLabel("Date of Birth",{exact:true}).fill("17/04/1990");
  await page.getByLabel(threeFixes?/^PAN Card Number/:"PAN Number",{exact:!threeFixes}).fill("ABCDE1234F");
  await page.getByLabel(threeFixes?/^Current Residential Address/:"Address Line 1",{exact:!threeFixes}).fill("Example Street");
  await page.getByLabel("City",{exact:true}).fill("Pune");
  await page.getByLabel("State",{exact:true}).fill("Maharashtra");
  await page.getByLabel("Pincode",{exact:true}).fill("411001");
  if(threeFixes) await page.getByLabel(/^Mobile Number/).fill(mobile);
  await page.getByLabel(/^Loan Amount/).fill("50000");
  await page.getByRole("button",{name:"Save and continue later",exact:true}).click();
  await page.waitForURL("**/portal/applications");
  await checkCollection("Draft");
  await page.goto(origin+`/portal/applications/${applicationId}`);
  assert.equal(await page.getByLabel(threeFixes?/^Full Name/:"Full Name",{exact:!threeFixes}).inputValue(),name);
  if(!threeFixes) {
    assert.equal(await page.getByLabel("PAN Number",{exact:true}).inputValue(),"");
    assert.equal(await page.getByLabel("PAN Number",{exact:true}).getAttribute("placeholder"),"Saved securely; leave blank to keep");
  } else assert.equal(await page.getByLabel(/^PAN Card Number/).inputValue(),"ABCDE1234F");
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await page.getByRole("button",{name:"Submit Application",exact:true}).click();
  await page.getByRole("button",{name:"Confirm submission",exact:true}).click();
  await page.waitForURL("**/portal/applications");
  await checkCollection("Active");
  await page.goto(origin+"/portal/profile/setup");
  await page.waitForURL("**/portal/profile");
  assert.equal(await page.getByLabel("Full Name",{exact:true}).inputValue(),name);
  assert.equal(await page.getByLabel("Email",{exact:true}).inputValue(),`applicant${index}@example.com`);
  await page.goto(origin+"/portal/applications/new");
  await page.getByRole("button",{name:/Business Loan/}).click();
  await page.getByLabel(/^Loan Amount/).fill("75000");
  assert.equal(await page.getByLabel("Full Name",{exact:true}).count(),0);
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await page.getByRole("button",{name:"Submit Application",exact:true}).click();
  await page.getByRole("button",{name:"Confirm submission",exact:true}).click();
  await page.waitForURL("**/portal/applications");
  // Respect the real, unchanged resend cooldown before checking this same mobile.
  await page.waitForTimeout(Math.max(0,61000-(Date.now()-sentAt)));
  // Existing account is disclosed only after OTP and never duplicated.
  await page.evaluate(()=>localStorage.clear());await page.goto(origin+"/register");
  await page.getByLabel("Mobile Number",{exact:true}).fill(mobile);
  await page.getByLabel("Create 4-Digit PIN",{exact:true}).fill("0472");
  await page.getByLabel("Confirm 4-Digit PIN",{exact:true}).fill("0472");
  await page.getByRole("button",{name:"Send OTP",exact:true}).click();
  await page.getByLabel("4-digit SMS OTP",{exact:true}).fill("8621");
  await page.getByRole("button",{name:"Verify OTP",exact:true}).click();
  await page.getByText("This verified mobile already has an account. Log in or use Forgot PIN.",{exact:true}).waitFor();
  await page.getByRole("link",{name:"Log in",exact:true}).click();
  await page.getByLabel("Registered mobile number",{exact:true}).fill(mobile);
  await page.getByLabel("4-digit PIN",{exact:true}).fill("0472");
  await page.getByRole("button",{name:"Log in",exact:true}).click();
  await page.waitForURL("**/portal");
  const owner=await (await context.request.post(api+"/auth/login",{data:{mobile:seed.ownerMobile,password:"OwnerPass1!"}})).json();
  if(!threeFixes) {
  const assigned=await context.request.post(api+`/applications/${applicationId}/assign`,{headers:{Authorization:`Bearer ${owner.data.access_token}`},data:{employee_id:seed.employeeId}});
  assert.equal(assigned.status(),200);
  }
  const staff=await (await context.request.post(api+"/auth/login",{data:{mobile:seed.employeeMobile,password:"InitialPass1!"}})).json();
  await page.evaluate(token=>{localStorage.clear();localStorage.setItem("afs_refresh_token",token);},staff.data.refresh_token);
  await page.goto(origin+`/applications/${applicationId}`);
  await page.getByText(name,{exact:true}).first().waitFor();
  assert.deepEqual(errors,[]);
  console.log(`PASS ${width}px: OTP → products → draft/resume → submit → populated profile → another loan → existing account/login → assigned Employee view`);
  if(collectionContext) {
    await collectionContext.unrouteAll({behavior:"wait"});
    await collectionContext.close();
  }
  await context.unrouteAll({behavior:"wait"});
  await context.close();
 }
} catch(error) { console.error("Failed route:",activePage?.url()); await activePage?.screenshot({path:"frontend/node_modules/.cache/new-registration-failure.png",fullPage:true}).catch(()=>{}); throw error; } finally { await browser.close(); }
