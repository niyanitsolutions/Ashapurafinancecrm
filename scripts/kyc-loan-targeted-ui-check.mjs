import assert from 'node:assert/strict';
import {mkdir, writeFile, unlink} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin='http://127.0.0.1:5188';
const output='docs/screenshots/kyc-loan-targeted-2026-12-07';
await mkdir(output,{recursive:true});
// Isolated component harness; no production API or authentication is used.
const fields=JSON.parse(execFileSync('backend/.venv/Scripts/python.exe',['-c','import json; from app.features.referral_partner_management.kyc_schemas import default_fields; print(json.dumps([f.model_dump() for f in default_fields()]))'],{env:{...process.env,PYTHONPATH:'backend',DEBUG:'false'},encoding:'utf8'}));
await mkdir('frontend/.tmp/kyc-targeted',{recursive:true});
await writeFile('frontend/.tmp/kyc-targeted/index.html','<div id="root"></div><script type="module" src="/.tmp/kyc-targeted/main.tsx"></script>');
await writeFile('frontend/.tmp/kyc-targeted/main.tsx',`import React from 'react';
import {createRoot} from 'react-dom/client';
import {MemoryRouter} from 'react-router-dom';
import {ProductSelectionPage} from '/src/features/customer/pages/ProductSelectionPage';
import {PartnerKycAdminPage} from '/src/features/referral_partner_management/pages/PartnerKycAdminPage';
import '/src/index.css';
const admin=location.search.includes('admin');
createRoot(document.getElementById('root')!).render(<MemoryRouter initialEntries={[admin?'/referral-partners/kyc/configuration':'/portal/applications/new?category=loan']}><div style={{padding:16}}>{admin?<PartnerKycAdminPage/>:<ProductSelectionPage/>}</div></MemoryRouter>);`);
const names=['Personal Loan','Business Loan','Property Loan','Home Loan','Used Bike Loan','Used Car Loan','New Car Loan','Machinery Loan','FD Based Credit Card','Education Loan'];
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results=[];
try {
for(const [width,height] of [[390,844],[844,390],[768,1024],[1366,900]]) {
 const context=await browser.newContext({viewport:{width,height}});
 let form={id:'form-1',form_version:1,fields,agreement_required:false,agreement_ids:[],aadhaar_format:'either',retention_days:365,retention_policy:'Synthetic private retention policy.',retention_policy_approved:true};
 const errors=[]; const selections=[];
 await context.route('**/api/v1/**',async route=>{
  const path=new URL(route.request().url()).pathname;
  let data=[];
  if(path.endsWith('/configuration/defaults')) data={fields,agreement_ids:[],aadhaar_format:'either'};
  else if(path.endsWith('/configuration')) {
   if(route.request().method()==='POST') form={...route.request().postDataJSON(),form_version:form.form_version+1};
   data=form;
  } else if(path.endsWith('/kyc/agreements')) data={id:'agreement-2',filename:'replacement.pdf',content_type:'application/pdf',version:1};
  else if(path.endsWith('/portal-products')) data=names.map((name,index)=>({id:`existing-loan-${index}`,name,status:'active'})).reverse();
  else if(route.request().method()==='POST') {selections.push(route.request().postDataJSON());data={id:'application-existing-flow'};}
  await route.fulfill({json:{success:true,data,error:null,meta:null}});
 });
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 await page.goto(origin+'/.tmp/kyc-targeted/index.html');
 await page.getByText('Education Loan',{exact:true}).waitFor();
 const buttons=page.getByRole('button');assert.equal(await buttons.count(),10);
 for(let i=0;i<10;i++) assert((await buttons.nth(i).textContent()).includes(names[i]));
 await page.getByText('For CIBIL Score Improvement',{exact:true}).waitFor();
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 const boxes=await buttons.evaluateAll(items=>items.map(el=>{const r=el.getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height};}));
 boxes.forEach((box,i)=>{assert(box.height>=44);if(i) assert(box.top-boxes[i-1].bottom>=16);});
 await page.screenshot({path:`${output}/loan-products-${width}.png`,fullPage:true});
 for(let index=0;index<10;index++) {
  if(index) {await page.goto(origin+'/.tmp/kyc-targeted/index.html');await page.getByText('Education Loan',{exact:true}).waitFor();}
  await page.getByRole('button').nth(index).click();
  assert.equal(selections.length,index+1);assert.equal(selections[index].product_id,`existing-loan-${index}`);
 }
 await page.goto(origin+'/.tmp/kyc-targeted/index.html?admin');
 const agreement=page.getByRole('combobox',{name:'Is an agreement required for Partner registration?'});
 await agreement.waitFor();assert.equal(await agreement.inputValue(),'false');
 await page.getByRole('button',{name:'Add Custom Field',exact:true}).click();
 const custom=page.locator('div.rounded-xl').filter({has:page.getByLabel('Field label',{exact:true}).last()}).last();
 const required=custom.getByLabel('Required',{exact:true});const hidden=custom.getByLabel('Hidden',{exact:true});
 assert.equal(await required.isChecked(),false);assert.equal(await hidden.isChecked(),false);
 await required.check();await hidden.check();assert.equal(await required.isChecked(),false);
 await page.getByRole('button',{name:'Preview Form',exact:true}).click();
 assert.equal(await page.getByLabel('New Field').count(),0);
 await page.getByRole('button',{name:'Publish New Form Version',exact:true}).click();
 await page.getByText('New KYC form version published.',{exact:true}).waitFor();
 await page.reload();await agreement.waitFor();assert.equal(await agreement.inputValue(),'false');
 await page.locator('input[type=file]').first().setInputFiles({name:'replacement.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-synthetic upload fixture')});
 await page.getByText('Uploaded: replacement.pdf',{exact:true}).waitFor();
 await agreement.selectOption('true');
 await page.getByRole('button',{name:'Publish New Form Version',exact:true}).click();
 await page.getByText('New KYC form version published.',{exact:true}).waitFor();
 assert.equal(form.agreement_required,true);assert.deepEqual(form.agreement_ids,['agreement-2']);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await page.screenshot({path:`${output}/kyc-configuration-${width}.png`,fullPage:true});
 assert.deepEqual(errors,[]);results.push({width,height,status:'passed',api:'intercepted synthetic responses',productCount:10});
 await context.close();
}
await writeFile(`${output}/results.json`,JSON.stringify(results,null,2));
} finally {await browser.close(); await unlink('frontend/.tmp/kyc-targeted/main.tsx'); await unlink('frontend/.tmp/kyc-targeted/index.html');}
console.log(JSON.stringify(results));
