import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin=`http://127.0.0.1:${process.env.AFS_KYC_UI_PORT}`;
const api=`http://127.0.0.1:${process.env.AFS_KYC_API_PORT}`;
const width=Number(process.env.AFS_KYC_WIDTH);
const partnerId=process.env.AFS_KYC_PARTNER_ID;
const fields=JSON.parse(process.env.AFS_KYC_FIELDS);
const image=Buffer.from(process.env.AFS_KYC_IMAGE,'base64');
const output='docs/screenshots/partner-kyc-review-2026-12-08';await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
await context.route('**/*',async route=>{const url=new URL(route.request().url());if(url.pathname.startsWith('/api/v1/')){const response=await route.fetch({url:api+url.pathname+url.search});return route.fulfill({response});}return url.origin===origin?route.continue():route.abort();});
const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));let stage='start';
const label=key=>fields.find(field=>field.key===key).label;
const card=key=>page.getByRole('article',{name:`Review ${label(key)}`,exact:true});
async function navigate(path){await page.evaluate(path=>{history.pushState({},'',path);dispatchEvent(new PopStateEvent('popstate'));},path);}
async function login(mobile,password){await page.goto(origin+'/login');await page.evaluate(()=>localStorage.clear());await page.reload();await page.getByRole('tab',{name:'Employee / Partner',exact:true}).click();await page.locator('#internal-mobile').fill(mobile);await page.locator('#internal-password').fill(password);await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL(url=>mobile==='9000000001'?url.pathname==='/dashboard':url.pathname.startsWith('/referral-portal'));}
async function capture(name){assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,`${name} overflow`);await page.screenshot({path:`${output}/${name}-${width}.png`,fullPage:true,animations:'disabled'});}
async function approve(key){await card(key).getByRole('button',{name:'Approve',exact:true}).click();await card(key).getByText('Approved',{exact:true}).waitFor();assert((await card(key).getByText('Approved',{exact:true}).getAttribute('class')).includes('text-green-800'));}
try {
 for(let i=0;i<100;i++){try{if((await fetch(origin)).ok)break;}catch{}await new Promise(r=>setTimeout(r,200));}
 stage='owner-version1';await login('9000000001','OwnerPass1!');await navigate(`/referral-partners/kyc-review?partner_id=${partnerId}`);await card('selfie').waitFor();
 assert.equal(await page.getByRole('article',{name:/^Review /}).count(),6);
 for(const key of ['aadhaar_pdf','pan_document','own_proof','signature'])await approve(key);
 await card('selfie').getByRole('button',{name:'Reject',exact:true}).click();await card('selfie').getByRole('alert').filter({hasText:'Enter a specific remark'}).waitFor();
 await card('selfie').getByLabel(`Reviewer remark for ${label('selfie')}`).fill('Photo is not clear. Please upload a new photograph.');await card('selfie').getByRole('button',{name:'Reject',exact:true}).click();await card('selfie').getByText('Rejected',{exact:true}).waitFor();
 await card('passbook').getByLabel(`Reviewer remark for ${label('passbook')}`).fill('Account holder name is not visible.');await card('passbook').getByRole('button',{name:'Reupload Required',exact:true}).click();await card('passbook').locator('span').filter({hasText:'Reupload Required'}).waitFor();
 await page.getByText(/9700030001.*reupload_required/).waitFor();
 await capture('owner-version1-corrections');
 stage='partner-corrections';await login('9700030001','PartnerPass1!');await navigate('/referral-portal/kyc');
 const summary=page.getByRole('region',{name:'KYC submission status'});await summary.getByText('Action Required - Please update your KYC documents.',{exact:true}).waitFor();
 await summary.getByText('Photo is not clear. Please upload a new photograph.',{exact:true}).waitFor();await summary.getByText('Account holder name is not visible.',{exact:true}).waitFor();
 await capture('partner-version1-feedback');
 for(const key of ['selfie','passbook']){await summary.getByRole('button',{name:`Update ${label(key)}`,exact:true}).click();await page.getByLabel(`Upload ${label(key)}`,{exact:true}).setInputFiles({name:`corrected-${key}.png`,mimeType:'image/png',buffer:image});await page.getByText(new RegExp(`corrected-${key}.png.*Uploaded for review`)).waitFor();}
 await page.getByRole('button',{name:'Submit KYC',exact:true}).click();await page.getByText('KYC submitted for Owner review.',{exact:true}).waitFor();await summary.getByText('Latest submitted KYC - Version 2',{exact:true}).waitFor();await summary.getByText('Awaiting Owner review.',{exact:false}).waitFor();
 const history=page.getByRole('heading',{name:'KYC Submission History',exact:true});await history.waitFor();await page.locator('summary').filter({hasText:'Version 1 -'}).click();await capture('partner-version2-history');
 stage='owner-version2';await login('9000000001','OwnerPass1!');await navigate(`/referral-partners/kyc-review?partner_id=${partnerId}`);await card('selfie').waitFor();
 await card('pan_document').getByText('Approved',{exact:true}).waitFor();await card('selfie').getByText('Pending',{exact:true}).waitFor();await card('passbook').getByText('Pending',{exact:true}).waitFor();
 await approve('selfie');await approve('passbook');
 const section=page.locator('section').filter({has:page.getByRole('button',{name:'Approve Complete KYC',exact:true})}).first();for(const checkbox of await section.locator('input[type=checkbox]').all())await checkbox.check();
 await page.getByRole('button',{name:'Approve Complete KYC',exact:true}).click();await page.getByText('KYC review recorded.',{exact:true}).waitFor();await capture('owner-version2-approved');assert.deepEqual(errors,[]);
 process.stdout.write(JSON.stringify({width,version2_approved:true,immutable_history:true,document_count:6}));
}catch(error){await page.screenshot({path:`${output}/failure-${width}.png`,fullPage:true}).catch(()=>{});throw new Error(`${stage}: ${error.stack}`);}finally{await browser.close();}
