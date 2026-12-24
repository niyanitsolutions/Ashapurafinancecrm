import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '../node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin = `http://127.0.0.1:${process.env.AFS_LOGIN_CACHE_PORT}`;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const output = 'frontend/node_modules/.cache/login-cache-browser';
await mkdir(output, { recursive: true });
const results = [];
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
async function api(context, path, options = {}) {
  const response = await context.request.fetch(origin + '/api/v1' + path, options);
  assert.equal(response.status(), 200, path + ' ' + await response.text());
  return (await response.json()).data;
}
try {
  for (const width of [1440, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    await page.goto(origin + '/login');
    const register = page.getByRole('link', { name: 'Create New Account', exact: true });
    const login = page.getByRole('button', { name: 'Log in', exact: true });
    await register.waitFor();
    const a = await register.boundingBox(), b = await login.boundingBox();
    // Existing mobile breakpoints may stack actions; document order stays Register first.
    assert.ok(a.y < b.y || a.x < b.x);
    assert.equal(await register.getAttribute('href'), '/register');
    await page.screenshot({ path: `${output}/login-${width}.png`, fullPage: true });
    await register.click(); await page.waitForURL('**/register');
    assert.equal(await page.locator('form').count(), 1);
    await page.getByLabel('Mobile Number',{exact:true}).fill('1');
    await page.getByRole('button',{name:'Send OTP',exact:true}).click();
    await page.getByText('Enter exactly 10 digits',{exact:true}).waitFor();
    await page.goto(origin + '/login?mode=employee');
    await page.getByRole('heading', { name: 'Employee Login', exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: 'Create New Account', exact: true }).count(), 0);
    await page.goto(origin + '/login?mode=partner');
    await page.getByRole('heading', { name: 'Partner Login', exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: 'Create New Account', exact: true }).count(), 0);
    await page.goto(origin+'/login');
    await page.getByLabel('Registered mobile number',{exact:true}).fill('9700900000');
    await page.getByLabel('4-digit PIN',{exact:true}).fill('0000');
    await page.getByRole('button',{name:'Log in',exact:true}).click();
    await page.getByRole('alert').filter({hasText:'Unable to sign in'}).waitFor();
    await page.getByRole('dialog',{name:'Need a customer account?',exact:true}).getByRole('button',{name:'Cancel',exact:true}).click();
    await page.getByLabel('4-digit PIN',{exact:true}).fill('4826');
    const [customerLogin]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/auth/pin/login')),page.getByRole('button',{name:'Log in',exact:true}).click()]);
    assert.equal(customerLogin.status(),200);assert.equal((await customerLogin.json()).data.role,'customer');
    await page.waitForURL(url=>url.pathname!=='/login');
    results.push({ check: 'customer-only-button-order-and-existing-register-route', width, passed: true });
    await context.close();
  }
  for (const [role, mobile, password, width] of [
    ['owner', '9000000001', 'OwnerPass1!', 1440],
    ['employee', process.env.AFS_LOGIN_CACHE_EMPLOYEE, 'InitialPass1!', 390],
  ]) {
    const context = await browser.newContext({ viewport: { width, height: 1000 }, reducedMotion: 'reduce' });
    const tokens = await api(context, '/auth/login', { method: 'POST', data: { mobile, password } });
    const headers = { Authorization: `Bearer ${tokens.access_token}` };
    await context.addInitScript(token => { if (!localStorage.getItem('afs_refresh_token')) localStorage.setItem('afs_refresh_token', token); }, tokens.refresh_token);
    const page = await context.newPage(); const errors = [];
    async function nav(name) { if(width<1024) await page.getByRole('button',{name:'Open menu',exact:true}).click(); await page.getByRole('link',{name,exact:true}).click(); }
    page.on('pageerror', e => errors.push(e.message));
    const date = new Date(); const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const today = iso(date); date.setDate(date.getDate() + 2); const due = iso(date);
    const name = `Browser Cache ${role}`;
    const payload = {date: today, remarks_date: today, due_date: today, bank: 'Browser Bank', customer_name: name, customer_number: role === 'owner' ? '9700880001' : '9700880002', status: 'NEXT FOLLOW UP', next_action: 'Review', remarks: 'Before browser edit'};
    const record = await api(context, '/daily-operations/follow-ups', { method: 'POST', headers, data: payload });
    const first = performance.now(); await page.goto(origin + '/daily-operations/follow-ups');
    const row = page.getByRole('row').filter({ hasText: name }); await row.waitFor();
    results.push({role, check:'first-rows', ms:Math.round(performance.now()-first)});
    await row.getByRole('button', {name:'Edit',exact:true}).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Next follow-up date',{exact:true}).fill(due.split('-').reverse().join('/'));
    await dialog.getByLabel("Today's case status / remarks",{exact:true}).fill(`Browser saved ${role}`);
    let responseAt;
    const saved = page.waitForResponse(r => r.url().includes('/follow-ups/' + record.id) && r.request().method() === 'PATCH').then(r=>{assert.equal(r.status(),200);responseAt=performance.now();return r;});
    await dialog.getByRole('button',{name:'Save changes',exact:true}).click(); await saved;
    await dialog.waitFor({state:'hidden'}); await row.getByText(`Browser saved ${role}`,{exact:true}).waitFor();
    assert.ok((await row.innerText()).includes(due.split('-').reverse().join('/')));
    results.push({role,check:'save-response-to-updated-row',ms:Math.round(performance.now()-responseAt)});
    await row.getByRole('button',{name:'Edit',exact:true}).click();
    await dialog.getByLabel('Follow-up status',{exact:true}).selectOption({label:'Re-Eligible'});
    const period=dialog.getByLabel('Re-Eligible duration',{exact:true});
    const eligible=dialog.getByLabel('Re-Eligible Date',{exact:true});
    for (const [value,days] of [['3',90],['6',180],['9',270],['12',365]]) {
      await period.selectOption(value); const expected=new Date();expected.setDate(expected.getDate()+days);
      assert.equal(await eligible.inputValue(),iso(expected).split('-').reverse().join('/')); assert.equal(await eligible.isDisabled(),true);
    }
    await period.selectOption('custom'); await eligible.fill('29/02/2028');
    await eligible.fill('31/02/2027');
    await period.selectOption('no'); assert.equal(await eligible.inputValue(),'');
    await period.selectOption('3');
    await dialog.getByLabel("Today's case status / remarks",{exact:true}).fill('');
    await dialog.getByRole('button',{name:'Save changes',exact:true}).click(); assert.equal(await dialog.isVisible(),true);
    await dialog.getByLabel("Today's case status / remarks",{exact:true}).fill(`Browser saved Re-Eligible ${role}`);
    await dialog.getByRole('button',{name:'Save changes',exact:true}).click(); await dialog.waitFor({state:'hidden'});
    const persisted=await api(context,'/daily-operations/follow-ups/'+record.id,{headers});
    assert.equal(persisted.reeligible_period,'3');assert.equal(persisted.remarks,`Browser saved Re-Eligible ${role}`);
    results.push({role,check:'all-date-options-remarks-and-real-persistence',passed:true});
    // Another authenticated request updates the server; the open UI must pick it up by polling.
    const writer=role==='employee'?await api(context,'/auth/login',{method:'POST',data:{mobile:'9000000001',password:'OwnerPass1!'}}):tokens;
    const external=performance.now();
    await api(context,'/daily-operations/follow-ups/'+record.id,{method:'PATCH',headers:{Authorization:`Bearer ${writer.access_token}`},data:{...payload,assigned_to:persisted.assigned_to,version:persisted.version,remarks:`External update ${role}`,due_date:due}});
    await row.getByText(`External update ${role}`,{exact:true}).waitFor({timeout:65000});
    results.push({role,check:'external-write-to-visible-row',ms:Math.round(performance.now()-external)});
    // Visit collection, then return using actual SPA links. Cold and warm requests stay native.
    await nav('Leads');
    await page.getByRole('link',{name:/^Document Collection/}).click();
    await page.getByRole('table',{name:'Document Collection customers'}).getByText('Synthetic Table Customer 00000',{exact:true}).waitFor();
    await nav('Daily Update'); await row.waitFor();
    const cdp=await context.newCDPSession(page);await cdp.send('Network.enable');
    await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:700,downloadThroughput:-1,uploadThroughput:-1});
    let revalidated=false, finished;const revalidation=new Promise(resolve=>{finished=resolve;});
    const responseListener=r=>{if(r.url().includes('/document-collection/grouped?')){revalidated=true;finished();}};page.on('response',responseListener);
    const returning=performance.now();await nav('Leads');await page.getByRole('link',{name:/^Document Collection/}).click();
    await page.getByRole('table',{name:'Document Collection customers'}).getByText('Synthetic Table Customer 00000',{exact:true}).waitFor();
    results.push({role,check:'cached-collection-return',ms:Math.round(performance.now()-returning),beforeRevalidation:!revalidated});assert.equal(revalidated,false);
    await revalidation;results.push({role,check:'background-revalidation',ms:Math.round(performance.now()-returning)});
    page.off('response',responseListener);await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});
    await page.screenshot({path:`${output}/collection-${role}.png`,fullPage:true});
    await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:700,downloadThroughput:-1,uploadThroughput:-1});
    let dailyFresh=false;let dailyDone;const dailyRevalidation=new Promise(resolve=>{dailyDone=resolve;});
    const dailyListener=r=>{if(new URL(r.url()).pathname==='/api/v1/daily-operations/follow-ups'){dailyFresh=true;dailyDone();}};page.on('response',dailyListener);
    const dailyReturn=performance.now();await nav('Daily Update');await row.getByText(`External update ${role}`,{exact:true}).waitFor();
    results.push({role,check:'cached-daily-return',ms:Math.round(performance.now()-dailyReturn),beforeRevalidation:!dailyFresh});assert.equal(dailyFresh,false);
    await dailyRevalidation;page.off('response',dailyListener);
    await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});
    if(role==='owner') {
      await nav('Leads');await page.getByRole('row').filter({hasText:process.env.AFS_LOGIN_CACHE_LEAD_NAME}).waitFor();
      await nav('Daily Update');await row.waitFor();
      await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:700,downloadThroughput:-1,uploadThroughput:-1});
      let leadsFresh=false;let leadsDone;const leadRevalidation=new Promise(resolve=>{leadsDone=resolve;});
      const leadListener=r=>{if(new URL(r.url()).pathname==='/api/v1/leads'){leadsFresh=true;leadsDone();}};page.on('response',leadListener);
      const leadReturn=performance.now();await nav('Leads');await page.getByRole('row').filter({hasText:process.env.AFS_LOGIN_CACHE_LEAD_NAME}).waitFor();
      results.push({role,check:'cached-leads-return',ms:Math.round(performance.now()-leadReturn),beforeRevalidation:!leadsFresh});assert.equal(leadsFresh,false);
      await leadRevalidation;page.off('response',leadListener);
      await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});

      await page.getByRole('button',{name:'9',exact:true}).click();
      await page.getByRole('button',{name:'Logout',exact:true}).click();await page.waitForURL('**/login');
      await page.getByRole('button',{name:'Employee',exact:true}).click();
      await page.getByLabel('Mobile number',{exact:true}).fill(process.env.AFS_LOGIN_CACHE_EMPLOYEE);
      await page.getByLabel('Password',{exact:true}).fill('InitialPass1!');
      await page.getByRole('button',{name:'Log in',exact:true}).click();await page.waitForURL(url=>url.pathname!=='/login');
      await nav('Leads');await page.getByRole('link',{name:/^Document Collection/}).click();
      assert.equal(await page.getByText('Synthetic Table Customer 00001',{exact:true}).count(),0);
      await page.getByRole('table',{name:'Document Collection customers'}).getByText('Synthetic Table Customer 00000',{exact:true}).waitFor();
      assert.equal(await page.getByText('Synthetic Table Customer 00001',{exact:true}).count(),0);
      results.push({role,check:'same-tab-logout-employee-login-no-owner-rows',passed:true});
    }
    assert.deepEqual(errors,[]);await context.close();
  }
} finally {
  await writeFile(output+'/results.json',JSON.stringify(results,null,2));await browser.close();
}
