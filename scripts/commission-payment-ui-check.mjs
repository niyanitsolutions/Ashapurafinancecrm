import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin=`http://127.0.0.1:${process.env.AFS_SYNC_UI_PORT}`;const api=`http://127.0.0.1:${process.env.AFS_SYNC_API_PORT}`;
const width=Number(process.env.AFS_SYNC_WIDTH);const apps=JSON.parse(process.env.AFS_SYNC_APPS);
const output='frontend/node_modules/.cache/commission-payment/browser';await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const ctx=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});let token;let stage='startup';const errors=[];
await ctx.route('**/*',async route=>{const url=new URL(route.request().url());try{if(url.pathname.startsWith('/api/v1/')){const response=await route.fetch({url:api+url.pathname+url.search});if(url.pathname==='/api/v1/auth/login'){const body=await response.json();token=body.data?.access_token;}return await route.fulfill({response});}return url.origin===origin?await route.continue():await route.abort();}catch(error){if(!/disposed|closed|aborted/i.test(error.message))throw new Error(`Local proxy failure: ${url.pathname}`);}});
const page=await ctx.newPage();page.on('pageerror',error=>errors.push(error.message));
async function login(mobile,password,role){await page.goto(origin+'/login');await page.evaluate(()=>localStorage.clear());await page.reload();await page.getByRole('button',{name:role,exact:true}).click();await page.getByLabel('Mobile number',{exact:true}).fill(mobile);await page.getByLabel('Password',{exact:true}).fill(password);await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL(url=>url.pathname!=='/login');}
async function request(path,body){return page.evaluate(async({path,body,token})=>{const r=await fetch('/api/v1'+path,{method:body?'POST':'GET',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});return {status:r.status,body:await r.json()};},{path,body,token});}
async function noOverflow(){assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Page overflow');}
try{
 for(let i=0;i<100;i++){try{if((await fetch(origin)).ok)break;}catch{}await new Promise(r=>setTimeout(r,200));}
 stage='owner-login';await login('9000000001','OwnerPass1!','Employee');
 const ledger=await request('/referral-partners/portal/ledger?page_size=100');assert.equal(ledger.status,200);
 const rows=ledger.body.data.filter(row=>apps.some(app=>app.application_code===row.application_code));assert.equal(rows.length,2);
 for(const row of rows){const approved=await request(`/referral-partners/portal/ledger/${row.id}/action`,{request_key:crypto.randomUUID(),version:row.version,action:'approve',reason:'Synthetic browser disbursement review'});assert.equal(approved.status,200);}
 await page.goto(origin+'/commission-ledger');
 const article=page.getByRole('article').filter({has:page.getByRole('heading',{name:rows[0].application_code,exact:true})});
 stage='partial-payment';await article.getByRole('button',{name:'Record Confirmed Payment',exact:true}).click();
 let dialog=page.getByRole('dialog',{name:'Record Confirmed Payment'});
 const full=(rows[0].earned_minor/100).toFixed(2);await dialog.locator(`input[value="${full}"]`).waitFor();
 await dialog.getByLabel('Payment Type').selectOption('partial');await dialog.getByLabel('Payment Amount (INR)').fill('500.00');
 await dialog.getByLabel('Payment Method').selectOption('upi');await dialog.getByText(/QR unavailable/).waitFor();
 assert.equal(await dialog.getByRole('img',{name:'UPI payment QR'}).count(),0);
 await dialog.getByLabel('Payment Type').selectOption('full');assert.equal(await dialog.getByLabel('Payment Amount (INR)').inputValue(),full);
 await dialog.getByLabel('Payment Type').selectOption('partial');await dialog.getByLabel('Payment Amount (INR)').fill('500.00');
 await dialog.getByLabel('Bank / Payment Reference').fill(`SYNTHETIC-${width}-PART`);await dialog.getByLabel('Payment Date').fill('2026-12-16T10:00');
 await dialog.getByLabel(/I confirm that payment was completed/).check();await noOverflow();await page.screenshot({path:`${output}/${width}-partial.png`,fullPage:true});
 await dialog.getByRole('button',{name:'Confirm and Record'}).click();await dialog.waitFor({state:'hidden'});
 stage='remaining-full';await article.getByRole('button',{name:'Record Confirmed Payment',exact:true}).click();dialog=page.getByRole('dialog',{name:'Record Confirmed Payment'});
 const remaining=((rows[0].earned_minor-50000)/100).toFixed(2);await dialog.locator(`input[value="${remaining}"]`).waitFor();
 await dialog.getByText(/QR unavailable/).waitFor();
 await dialog.getByLabel('Bank / Payment Reference').fill(`SYNTHETIC-${width}-FULL`);await dialog.getByLabel('Payment Date').fill('2026-12-16T10:01');await dialog.getByLabel(/I confirm that payment was completed/).check();
 await dialog.getByRole('button',{name:'Confirm and Record'}).click();await dialog.waitFor({state:'hidden'});await article.getByText('Paid',{exact:true}).first().waitFor();
 assert.equal(await article.getByRole('button',{name:'Record Confirmed Payment'}).isDisabled(),true);
 const updated=await request(`/referral-partners/portal/ledger/${rows[0].id}/payment-preparation`);assert.equal(updated.body.data.outstanding_minor,0);
 const partnerIndex=Math.floor(Number(apps[0].mobile.charAt(6)));
 const partnerMobile=partnerIndex===0?'9700000001':`97000992${String(partnerIndex).padStart(2,'0')}`;
 stage='partner-kyc';await login(partnerMobile,'PartnerPass1!','Partner');await page.goto(origin+'/referral-portal/kyc');
 await page.getByRole('region',{name:'Saved payment details'}).waitFor();
 const upi=page.getByRole('region',{name:'Saved payment details'}).getByLabel('UPI ID',{exact:true});await upi.fill(' New.Partner@FutureBank ');await page.getByRole('button',{name:'Save UPI ID',exact:true}).click();await page.getByText('KYC update in progress. Your previously approved details remain in use until the Owner approves this version.').waitFor();await noOverflow();await page.screenshot({path:`${output}/${width}-kyc.png`,fullPage:true});
 stage='partner-paid';await page.goto(origin+'/referral-portal/commissions');const paid=page.getByRole('article').filter({has:page.getByRole('heading',{name:rows[0].application_code,exact:true})});await paid.getByText('Paid',{exact:true}).first().waitFor();assert((await paid.getAttribute('class')).includes('border-success'));await noOverflow();await page.screenshot({path:`${output}/${width}-paid.png`,fullPage:true});
 await page.goto(origin+'/referral-portal/payouts');await page.getByRole('heading',{name:'Payout History',exact:true}).waitFor();await noOverflow();
 assert.deepEqual(errors,[]);const result={width,payments_verified:true,partial_and_full:true,upi_saved:true,qr_unavailable_honestly:true,green_paid:true,page_errors:errors};await writeFile(`${output}/${width}-result.json`,JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}catch(error){console.error(JSON.stringify({stage,error:error.message,stack:error.stack}));process.exitCode=1;}finally{await ctx.unrouteAll({behavior:'ignoreErrors'});await ctx.close();await browser.close();}
