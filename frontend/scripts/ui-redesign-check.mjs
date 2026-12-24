// Local layout/contract checks only. No real customer data or backend connection.
import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '../node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const origin='http://127.0.0.1:5186';
const output=process.env.UI_OUTPUT||'node_modules/.cache/ui-redesign';
await mkdir(`${output}/screenshots`,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const long='Customer requested a follow-up after reviewing all available documents. '.repeat(8);
const row={id:'aaaaaaaaaaaaaaaaaaaaaa01',customer_id:'aaaaaaaaaaaaaaaaaaaaaa02',date:'2026-12-20',customer_name:'Synthetic Customer',customer_number:'9000000088',loan_type:'Personal Loan',bank:'Synthetic Bank',banks:['Synthetic Bank'],remarks:long,employee_name:'Synthetic Employee',due_date:'2026-12-27',reeligible_date:'2027-01-01',status:'NEXT FOLLOW UP',status_display:'Next follow-up',inquiry:long,resolution_notes:long,next_action:long,rejection_reason:long,approved_amount:100000,disbursed_amount:90000,recorded_seconds:3600,login_at:'2026-12-20T04:00:00Z',logout_at:'2026-12-20T05:00:00Z',assigned_to_name:'Synthetic Employee',priority:'NORMAL',version:1};
const lead={id:row.id,lead_code:'AFS-LEAD-TEST',full_name:row.customer_name,mobile:row.customer_number,product_name:'Personal Loan',source_name:'Manual',status:'rejected',stage:'rejected',rejected_reason:long,rejected_by_name:'Synthetic Owner',rejected_at:'2026-12-20T04:00:00Z',created_at:'2026-12-19T04:00:00Z'};
const transfer={id:row.id,entity:'lead',record_id:row.id,code:'AFS-LEAD-TEST',customer_name:row.customer_name,direction:'incoming',sender_name:'Synthetic Sender',recipient_name:'Synthetic Receiver',created_at:'2026-12-20T04:00:00Z',status:'pending',sequence:1,reason:'Synthetic transfer',can_update:true,can_transfer:true,daily:row,events:[]};
const follow=['DATE','LOAN TYPE','BANK / NBFCs','CX NAME','CX NUMBER','TODAY CASE STATUS','EMPLOYEE NAME','NEXT FOLLOW-UP','RE-ELIGIBLE DATE'];
const transferred=['Date','Loan Type','Bank / NBFC','CX Name','CX Number','Today Case Status','Employee Name','Next Follow-up','Re-Eligible Date','Actions'];
const financial=['Customer Name','Customer Number','Application ID','Loan Type','Approved Bank Name','Approved Amount','Disbursed Amount','Disbursement Date','Assigned Employee','Remarks','Top-up Remarks'];
const progress=['DATE','CX NAME','CX NUMBER','BANK / NBFC','TODAY CASE STAGE',"WHAT'S NEXT?",'NEXT FOLLOW-UP','APPROVED AMOUNT','EMPLOYEE NAME'];
const specs=[
 ['register','/register',null],
 ['leads-transferred','/leads/transferred',transferred],
 ['leads-rejected','/leads/rejected',['','Code','Name','Mobile','Source','Product','Rejected By','Rejected On','Reason','Status','Created On','Actions']],
 ['follow-ups','/daily-operations/follow-ups',['',...follow,'Actions']],
 ['reeligible','/daily-operations/follow-ups?workflow=reeligible',['',...follow.filter(x=>!['EMPLOYEE NAME','NEXT FOLLOW-UP','RE-ELIGIBLE DATE'].includes(x)),'RE-ELIGIBLE DATE','EMPLOYEE NAME','Actions']],
 ['disburse','/daily-operations/follow-ups?workflow=disburse',['',...financial,'Actions']],
 ['topup','/daily-operations/follow-ups?workflow=topup',['',...financial.slice(0,8),'Next Eligibility Date',...financial.slice(8),'Actions']],
 ['daily-rejected','/daily-operations/rejected',['','Rejection reason',...follow,'Actions']],
 ['progress','/daily-operations/progress',[...progress,'Actions']],
 ['sessions','/daily-operations/sessions',['DATE','EMPLOYEE NAME','LOGIN TIME','LOGOUT TIME','DURATION','STATUS','Actions']],
 ['issues','/daily-operations/issues',['DATE','EMPLOYEE NAME','INQUIRY OR ISSUE','ASSIGNED TO','PRIORITY','STATUS','RESOLUTION NOTES','Actions']],
 ['import','/daily-operations/transfers',null],
 ['daily-transferred','/daily-operations/transferred',transferred],
];
const results=[];const requests=[];
try{
 const widths=process.env.UI_WIDTHS?process.env.UI_WIDTHS.split(',').map(Number):[320,375,390,480,768,1024,1280,1440,1920];
 for(let batch=0;batch<widths.length;batch+=3){
 await Promise.all(widths.slice(batch,batch+3).map(async width=>{
  for(const [name,path,headers] of specs){
   const context=await browser.newContext({viewport:{width,height:960},reducedMotion:'reduce'});
   if(name!=='register')await context.addInitScript(()=>localStorage.setItem('afs_refresh_token','synthetic-only'));
   await context.route('**/*',async route=>{
    const url=new URL(route.request().url());
    if(!url.pathname.startsWith('/api/v1/'))return url.origin===origin?route.continue():route.abort();
    const p=url.pathname.slice(7);requests.push({p,query:url.search,method:route.request().method()});let data=[];
    if(p==='/auth/refresh')data={access_token:'synthetic-access',refresh_token:'synthetic-only'};
    else if(p==='/auth/profile')data={user_id:'aaaaaaaaaaaaaaaaaaaaaaaa',role:'owner',name:'Synthetic Owner',must_change_password:false};
    else if(p==='/customer-registration/start')data={challenge_id:'synthetic-challenge',masked_mobile:'******0088',expires_in:600,resend_after:60,message:'Synthetic OTP sent'};
    else if(p.endsWith('/follow-up'))data=row;
    else if(p.endsWith('/employees'))data=[{id:'bbbbbbbbbbbbbbbbbbbbbbbb',name:'Synthetic Employee',code:'TEST'}];
    else if(p==='/dashboard/nav')data=['dashboard','leads','loan_cases','daily_follow-ups','daily_progress','daily_sessions','daily_issues'].map((key,order)=>({key,label:key,route:'/',order}));
    else if(p.includes('unread-count'))data={count:0};
    else if(p.endsWith('/identity'))data={employee_id:null,can_transfer:true};
    else if(p.endsWith('/eligibility'))data=JSON.parse(route.request().postData()||'{}').records.map(r=>({...r,requested_id:r.record_id,requested_entity:r.entity,eligible:true}));
    else if(p==='/leads/employee-transfers')data={items:[transfer,{...transfer,id:'aaaaaaaaaaaaaaaaaaaaaa03',daily:{...row,remarks:'Short case status'}}],total:60};
    else if(p.startsWith('/leads/employee-transfers/')&&p.endsWith('/history'))data={items:[transfer],total:1};
    else if(p==='/leads')data=[lead];
    else if(p.endsWith('/counts'))data={fresh:2,rejected:1,normal:2,transferred:2,reeligible:2,disburse:2,topup:2};
    else if(p==='/daily-operations/lookups')data={self_id:'aaaaaaaaaaaaaaaaaaaaaaaa',employees:[{id:'bbbbbbbbbbbbbbbbbbbbbbbb',name:'Synthetic Employee'}],leads:[],cases:[]};
    else if(p.includes('status-options'))data=[{id:'status1',value:'NEXT FOLLOW UP',name:'Next follow-up',is_active:true}];
    else if(p.endsWith('/preview'))data={id:'preview-test',policy:'test',rows:[{row:2,values:{customer_name:'Synthetic Customer'},errors:[]}]};
    else if(p.endsWith('/confirm'))data={inserted:1,updated:0,skipped:0,rejected:0,errors:[]};
    else if(p.startsWith('/daily-operations/'))data=/\/[a-f0-9]{24}$/.test(p)?{...row,history:[]}:{items:[row,{...row,id:'aaaaaaaaaaaaaaaaaaaaaa03',customer_name:'Second Synthetic Customer',remarks:'Short case status'}],total:40,statuses:{}};
    return route.fulfill({contentType:'application/json',body:JSON.stringify({success:true,data,error:null,meta:p==='/leads'?{pagination:{total:40,page:1,page_size:20,total_pages:2}}:null})});
   });
   const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
   try{
    await page.goto(origin+path,{waitUntil:'networkidle',timeout:60000});
    if(headers){await page.locator('table').first().waitFor();assert.deepEqual(await page.locator('table').first().locator('thead th').allTextContents(),headers);assert.equal(await page.locator('table').first().locator('tbody tr').count()>0,true);}
    else if(name==='register')await page.getByLabel('Mobile Number').waitFor();
    else await page.getByLabel('Destination work area').waitFor();
    const overflow=await page.evaluate(()=>({document:document.documentElement.scrollWidth,width:innerWidth}));
    assert.ok(overflow.document<=width+1,`${name} ${width} page overflow ${JSON.stringify(overflow)}`);
    assert.deepEqual(errors,[]);
    if(headers)assert.equal(await page.locator('table').first().locator('th').evaluateAll(cells=>cells.every(e=>getComputedStyle(e).display!=='none'&&getComputedStyle(e).visibility!=='hidden')),true);
    if(name==='register'){assert.equal(await page.getByAltText('Ashapura Financial Services logo').count(),1);}
    if(name==='progress'){await page.getByLabel('Show login and disbursement details').check();assert.deepEqual(await page.locator('thead th').allTextContents(),[...progress,'DATE OF LOGIN','AGE (DAYS)','DATE OF DISBURSE','DISBURSED AMOUNT','UPDATE DATE','Actions']);}
    if(name.includes('transferred')){await page.getByRole('button',{name:'All transfer history',exact:true}).click();await page.waitForTimeout(250);assert.deepEqual(await page.locator('thead th').allTextContents(),headers);}
    if(name==='import'){await page.getByLabel('Upload CSV or XLSX').setInputFiles({name:'synthetic.csv',mimeType:'text/csv',buffer:Buffer.from('customer_name\nSynthetic Customer')});await page.getByRole('button',{name:'Validate & preview'}).click();await page.getByRole('region',{name:'Import preview'}).waitFor();assert.deepEqual(await page.locator('thead th').allTextContents(),['Row','Mapped values','Validation']);}
    const disclosure=page.locator('.crm-long-text').first();if(await disclosure.count()){await disclosure.locator('summary').click();assert.equal(await disclosure.getAttribute('open'),'');assert.equal(await disclosure.locator('.crm-complete-text').textContent(),long);await disclosure.locator('summary').click();}
    if(process.env.UI_INTERACTIONS){
     if(name==='register'){
      await page.getByRole('button',{name:'Send OTP',exact:true}).click();assert.ok(await page.locator('[aria-invalid="true"]').count()>0);
      await page.getByLabel('Mobile Number').fill('9000000088');await page.getByLabel('Create 4-Digit PIN').fill('0472');await page.getByLabel('Confirm 4-Digit PIN').fill('0472');await page.getByRole('button',{name:'Send OTP',exact:true}).click();await page.getByLabel('4-digit SMS OTP').waitFor();assert.equal(await page.getByRole('button',{name:/Resend OTP in/}).isDisabled(),true);
     }
     if(name==='leads-rejected'){
      assert.ok(await page.locator('a[title="View"]').count()>0);const del=page.getByRole('button',{name:'Delete',exact:true}).last();assert.equal(await del.getAttribute('title'),'Delete');await del.click();await page.getByRole('dialog').waitFor();await page.getByRole('button',{name:'Cancel',exact:true}).click();assert.equal(requests.filter(r=>r.method==='DELETE').length,0);
     }
     if(name.includes('transferred')){
      await page.getByRole('combobox',{name:/^Direction/}).selectOption('incoming');await page.getByRole('combobox',{name:/^Status/}).selectOption('pending');await page.getByLabel('Search lead code, customer or permitted mobile').fill('Synthetic');await page.waitForTimeout(400);assert.ok(requests.some(r=>r.p==='/leads/employee-transfers'&&r.query.includes('direction=incoming')&&r.query.includes('status=pending')&&r.query.includes('search=Synthetic')));
      await page.getByRole('button',{name:'View History',exact:true}).first().click();await page.getByRole('dialog').waitFor();await page.getByRole('button',{name:'Close',exact:true}).click();
     }
     if(['follow-ups','progress','sessions','issues','reeligible','disburse','topup','daily-rejected'].includes(name)){
      await page.locator('summary').filter({hasText:'More filters'}).click();await page.getByLabel('From date',{exact:true}).waitFor();await page.getByRole('button',{name:'Clear filters',exact:true}).click();await page.locator('summary').filter({hasText:'More filters'}).click();
     }
     assert.deepEqual(errors,[]);
    }
    await page.screenshot({path:`${output}/screenshots/${name}-${width}.png`,fullPage:true});
    results.push({name,width,columns:headers?.length??0,result:'PASS'});
   }catch(e){await page.screenshot({path:`${output}/screenshots/FAIL-${name}-${width}.png`,fullPage:true});throw e;}
   finally{await context.close();}
  }
  console.log(`Checked ${width}px`);
 }));
 }
}finally{await writeFile(`${output}/browser-results.json`,JSON.stringify({results,requests},null,2));await browser.close();}
console.log(`PASS: ${results.length} page/viewport checks`);
