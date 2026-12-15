import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {chromium} from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';

const origin = `http://127.0.0.1:${process.env.AFS_PARTNER_UI_PORT}`;
const api = `http://127.0.0.1:${process.env.AFS_PARTNER_API_PORT}`;
const width = Number(process.env.AFS_PARTNER_WIDTH);
const partnerId = process.env.AFS_PARTNER_ID;
const productId = process.env.AFS_PARTNER_PRODUCT;
const image = Buffer.from(process.env.AFS_PARTNER_IMAGE, 'base64');
const output = process.env.AFS_PARTNER_UI_OUTPUT || 'frontend/node_modules/.cache/partner-shared-workflow/browser';
await mkdir(output, {recursive: true});
const browser = await chromium.launch({executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
const context = await browser.newContext({viewport: {width, height: 1000}, reducedMotion: 'reduce'});
let token; let stage = 'startup'; const errors = [];
async function proxy(route) {
  const url = new URL(route.request().url());
  if (url.hostname.endsWith('.amazonaws.com') && route.request().method() === 'PUT') return route.fulfill({status: 200, body: ''});
  if (!url.pathname.startsWith('/api/v1/')) return url.origin === origin ? route.continue() : route.abort();
  const response = await route.fetch({url: api + url.pathname + url.search});
  if (url.pathname.endsWith('/login')) { const body = await response.json(); if (body.data?.access_token) token = body.data.access_token; }
  await route.fulfill({response});
}
await context.route('**/*',proxy);
const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
async function navigate(path) {
  await page.evaluate(path => { history.pushState({}, '', path); dispatchEvent(new PopStateEvent('popstate')); }, path);
}
async function checkAssistedCustomer(mobile, initialPin) {
  const savedToken=token;
  const customerContext=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
  await customerContext.route('**/*',proxy);
  const customer=await customerContext.newPage();
  try {
    await customer.goto(origin+'/login');
    await customer.getByLabel('Registered mobile number',{exact:true}).fill(mobile);
    await customer.getByLabel('4-digit PIN',{exact:true}).fill(initialPin);
    await customer.getByRole('button',{name:'Log in',exact:true}).click();
    await customer.waitForURL(url=>url.pathname.startsWith('/portal'));
    await customer.evaluate(()=>localStorage.clear());await customer.goto(origin+'/login');
    await customer.getByRole('button',{name:'Forgot PIN',exact:true}).click();
    await customer.getByLabel('Registered mobile number',{exact:true}).fill(mobile);
    await customer.getByRole('button',{name:'Send verification code',exact:true}).click();
    await customer.getByLabel('4-digit OTP',{exact:true}).fill('8621');
    await customer.getByRole('button',{name:'Verify OTP',exact:true}).click();
    await customer.getByLabel('New 4-digit PIN',{exact:true}).fill('5826');
    await customer.getByLabel('Confirm PIN',{exact:true}).fill('5826');
    await customer.getByRole('button',{name:'Save PIN',exact:true}).click();
    await customer.getByRole('button',{name:'Return to login',exact:true}).click();
    await customer.getByLabel('4-digit PIN',{exact:true}).fill(initialPin);
    const rejected=customer.waitForResponse(r=>r.url().includes('/auth/pin/login')&&r.status()===401);
    await customer.getByRole('button',{name:'Log in',exact:true}).click();await rejected;
    await customer.getByRole('button',{name:'Cancel',exact:true}).click();
    await customer.getByLabel('4-digit PIN',{exact:true}).fill('5826');
    await customer.getByRole('button',{name:'Log in',exact:true}).click();
    await customer.waitForURL(url=>url.pathname.startsWith('/portal'));
  } finally {await customerContext.close();token=savedToken;}
}
async function login(mobile, password) {
  await page.goto(origin + '/login');
  await page.evaluate(() => localStorage.clear()); await page.reload();
  await page.getByRole('button', {name: (mobile === '9000000001' || mobile === '9000080001') ? 'Employee' : 'Partner', exact: true}).click();
  await page.getByLabel('Mobile number',{exact:true}).fill(mobile); await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button', {name: 'Log in', exact: true}).click();
  await page.waitForURL(url => (mobile === '9000000001' || mobile === '9000080001') ? url.pathname === '/dashboard' : url.pathname.startsWith('/referral-portal'));
}
async function request(path, body) {
  return page.evaluate(async ({path, body, token}) => {
    const response = await fetch('/api/v1' + path, {method: body ? 'POST' : 'GET', headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'}, ...(body ? {body: JSON.stringify(body)} : {})});
    return {status: response.status, body: await response.json()};
  }, {path, body, token});
}
try {
  for (let attempt = 0; attempt < 100; attempt++) {
    try { if ((await fetch(origin, {signal: AbortSignal.timeout(1000)})).ok) break; } catch {}
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  stage = 'pending-kyc'; await login('9700030001', 'PartnerPass1!');
  await page.getByRole('heading', {name:'Partner Dashboard',exact:true}).waitFor();
  await navigate('/referral-portal/add-customer');
  await page.getByText(/Customer referrals are available only after/).waitFor();
  await page.reload(); await page.getByText(/Customer referrals are available only after/).waitFor();
  assert.equal(await page.getByRole('button',{name:'Save Customer Draft'}).count(),0);
  await navigate('/referral-portal');
  await page.getByRole('heading',{name:'Partner Dashboard',exact:true}).waitFor();
  if(width < 768) {
    await page.getByRole('button',{name:'Open partner navigation'}).click();
    const menu=page.getByRole('dialog',{name:'Partner navigation'});
    await menu.getByRole('button',{name:'Add Customer',exact:true}).waitFor();
    assert(await menu.getByRole('button',{name:'Add Customer',exact:true}).isDisabled());
    await menu.getByRole('link',{name:'Complete KYC',exact:true}).click();
    assert.equal(await page.getByRole('dialog').count(),0);
  } else {
    assert(await page.getByRole('button',{name:'Add Customer',exact:true}).isDisabled());
    await page.getByRole('link',{name:'Complete KYC',exact:true}).click();
  }
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.getByRole('heading', {name: 'Complete Partner KYC'}).waitFor();
  assert.equal(await page.getByLabel('Full Name *', {exact: true}).getAttribute('readonly'), '');
  await page.getByRole('button', {name: 'Preview Document'}).first().click();
  await page.getByRole('dialog').waitFor(); await page.getByRole('link', {name: 'Download authorized copy'}).waitFor(); await page.keyboard.press('Escape');
  const canvas = page.locator('canvas').first(); await canvas.scrollIntoViewIfNeeded(); const box = await canvas.boundingBox();
  await page.mouse.move(box.x + 20, box.y + 30); await page.mouse.down(); await page.mouse.move(box.x + 110, box.y + 65, {steps: 8}); await page.mouse.move(box.x + 200, box.y + 30, {steps: 8}); await page.mouse.up();
  assert.equal(await page.getByRole('button', {name: 'Type', exact: true}).count(), 0);
  const signatureUploaded = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/me/kyc/documents'));
  await page.getByRole('button', {name: 'Save Signature Image'}).click(); assert.equal((await signatureUploaded).status(), 200);
  const submitted = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/me/kyc/submit'));
  await page.getByRole('button', {name: 'Submit KYC', exact: true}).click();
  assert.equal((await submitted).status(), 200);
  await page.getByText('KYC submitted for Owner review.', {exact: true}).waitFor();
  await page.screenshot({path: `${output}/kyc-submitted-${width}.png`, fullPage: true});
  stage = 'owner-review'; await login('9000000001', 'OwnerPass1!'); await navigate(`/referral-partners/kyc-review?partner_id=${partnerId}`);
  await page.getByRole('button', {name: 'Approve Complete KYC'}).waitFor();
  const section = page.locator('section').filter({has: page.getByRole('button', {name: 'Approve Complete KYC'})});
  const documents = await section.getByRole('button', {name: 'Approve', exact: true}).count();
  for (let index = 0; index < documents; index++) {
    const reviewed = page.waitForResponse(r => r.request().method() === 'POST' && /\/kyc\/documents\/[^/]+\/review$/.test(new URL(r.url()).pathname));
    const refreshed = page.waitForResponse(r => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/kyc/review/' + partnerId));
    await section.getByRole('button', {name: 'Approve', exact: true}).nth(index).click(); assert.equal((await reviewed).status(), 200); await refreshed;
  }
  for (const checkbox of await section.locator('input[type=checkbox]').all()) await checkbox.check();
  await page.getByRole('button', {name: 'Approve Complete KYC'}).click(); await page.getByText('KYC review recorded.', {exact: true}).waitFor();
  await navigate('/referral-partners'); await page.getByRole('row').filter({hasText: '9700030001'}).getByRole('button', {name: 'Activate', exact: true}).click(); await page.getByText('Partner account activated.', {exact: true}).waitFor();
  await navigate(`/referral-partners/${partnerId}/settings`); await page.getByLabel('Customer-link submission mode').selectOption('direct_to_afs'); await page.getByRole('button', {name: 'Save Partner Settings'}).click(); await page.getByText('Prospective Partner settings saved.', {exact: true}).waitFor();
  stage = 'owner-form-builder'; await navigate('/referral-partners/kyc-configuration'); await page.getByRole('button', {name: 'Add Custom Field'}).click(); await page.getByLabel('Field label', {exact: true}).last().fill('Synthetic reference note');
  await page.getByRole('button', {name: 'Preview Form'}).click(); await page.getByRole('heading', {name: 'Interactive Form Preview'}).waitFor(); await page.getByLabel('Synthetic reference note', {exact: true}).fill('Transient preview value');
  await page.getByRole('combobox', {name: /House Ownership Type/}).selectOption('rented'); assert.equal(await page.getByLabel('Preview Rental Agreement').isDisabled(), true);
  await page.getByRole('button', {name: 'Edit Fields'}).click(); const publishedForm = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/kyc/configuration'));
  await page.getByRole('button', {name: 'Publish New Form Version'}).click(); assert.equal((await publishedForm).status(), 200); await page.getByText(/^KYC form version \d+ published\.$/).waitFor();
  stage = 'manual-referral'; await login('9700030001', 'PartnerPass1!');
  await page.getByRole('heading',{name:'Partner Dashboard',exact:true}).waitFor();
  await page.locator('aside').getByRole('link',{name:'Add Customer',exact:true,includeHidden:true}).waitFor({state:'attached'});
  await page.getByText('Loading Partner metrics...', {exact:true}).waitFor({state:'hidden'});
  await page.screenshot({path:`${output}/approved-dashboard-${width}.png`,fullPage:true});
  for(const label of ['My Referrals','Commission Rules','My Commissions','Payout History','Profile & Security','Notifications','Complete KYC','Dashboard']) {
    if(width<768) await page.getByRole('button',{name:'Open partner navigation'}).click();
    const navigation=page.getByRole('navigation',{name:'Partner navigation'}).filter({visible:true});
    await navigation.getByRole('link',{name:label,exact:true}).click();
    assert.equal(await page.getByRole('dialog').count(),0);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,`${label} overflow`);
  }
  await page.goBack(); await page.waitForURL('**/referral-portal/kyc');
  await page.goForward(); await page.waitForURL('**/referral-portal');
  await page.reload(); await page.getByRole('heading',{name:'Partner Dashboard',exact:true}).waitFor();
  if(width<768) {
    await page.getByRole('button',{name:'Open partner navigation'}).click();
    const menu=page.getByRole('dialog',{name:'Partner navigation'});
    assert.equal(await menu.getByRole('link',{name:'Dashboard',exact:true}).getAttribute('aria-current'),'page');
    await page.screenshot({path:`${output}/mobile-navigation-${width}.png`,fullPage:true});
    await page.keyboard.press('Escape'); assert.equal(await page.getByRole('dialog').count(),0);
  } else assert.equal(await page.getByRole('navigation',{name:'Partner navigation'}).getByRole('link',{name:'Dashboard',exact:true}).getAttribute('aria-current'),'page');
  await navigate('/referral-portal/add-customer');
  await page.getByLabel('Customer Date of Birth', {exact: true}).fill('15/08/1998'); await page.getByLabel('Customer Name', {exact: true}).fill('Browser Synthetic Customer'); await page.getByLabel('Customer Mobile', {exact: true}).fill('9700059900');
  await page.getByLabel('Loan Product').selectOption(productId);
  await page.getByLabel(/I have the customer's authorization/).check(); await page.getByRole('button', {name: 'Save Customer Draft'}).click();
  await page.waitForURL('**/referral-portal/applications/*'); const canonicalPath=new URL(page.url()).pathname;
  await page.getByLabel(/Loan Amount/).fill('500000');await page.getByRole('button',{name:'Continue',exact:true}).click();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'Shared draft documents overflow');
  const uploaded = page.waitForResponse(r => r.request().method() === 'POST' && /\/me\/referrals\/[^/]+\/documents$/.test(new URL(r.url()).pathname));
  await page.locator('input[type=file]').first().setInputFiles({name:'synthetic-pan.png',mimeType:'image/png',buffer:image});assert.equal((await uploaded).status(),200);
  await page.getByText('1 / 1 required documents completed',{exact:true}).waitFor();await page.getByRole('button',{name:'Continue',exact:true}).click();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'Shared draft review overflow');
  assert.equal(await page.getByRole('button',{name:'Submit for Partner Review',exact:true}).count(),0);
  await page.getByRole('button',{name:'Submit to AFS',exact:true}).click();await page.getByRole('dialog').getByRole('button',{name:'Confirm submission',exact:true}).click();
  await page.waitForURL('**/referral-portal/referrals');await navigate(canonicalPath);
  await page.getByText('submitted to afs',{exact:true}).waitFor();
  const tabWarning=page.getByRole('dialog',{name:'Already Open'});if(await tabWarning.isVisible()){await tabWarning.getByRole('button',{name:'Continue',exact:true}).click();await tabWarning.waitFor({state:'hidden'});}
  assert.equal(await page.getByRole('button',{name:'Save and continue later',exact:true}).count(),0);await page.screenshot({path:`${output}/referral-submitted-${width}.png`,fullPage:true});
  stage = 'partner-created-customer-pin';await checkAssistedCustomer('9700059900','1998');
  stage = 'customer-link'; await navigate('/referral-portal/customer-links'); await page.getByLabel('Loan Product').selectOption(productId);
  const generated = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/me/customer-links'));
  await page.getByRole('button', {name: 'Generate Link', exact: true}).click(); const link = (await (await generated).json()).data;
  await navigate(link.path); await page.waitForURL(url=>url.pathname==='/login');await page.getByRole('button', {name: 'Sign out to use Customer Login'}).click();assert.equal(await page.getByRole('checkbox').count(),0);
  await page.locator('#pin-mobile').fill('9700059901'); await page.locator('#login-pin').fill('2468'); await page.getByRole('button', {name: 'Log in', exact: true}).filter({visible: true}).click();
  await page.getByRole('heading',{name:'New Application',exact:true}).waitFor();await page.getByLabel(/Loan Amount/).fill('100000');await page.getByLabel(/I authorize AFS and the referring Partner/).check();await page.getByRole('button',{name:'Continue',exact:true}).click();await page.waitForURL('**/portal/applications/*'); await page.getByRole('heading',{name:'Required Documents',exact:true}).waitFor();
  await page.locator('input[type=file]').first().setInputFiles({name: 'synthetic-pan.png', mimeType: 'image/png', buffer: image});
  await page.getByText('1 / 1 required documents completed', {exact: true}).waitFor(); await page.getByRole('button', {name: 'Continue', exact: true}).click();
  const customerSubmitted = page.waitForResponse(r => r.request().method() === 'POST' && /\/applications\/[^/]+\/submit$/.test(new URL(r.url()).pathname));
  await page.getByRole('button', {name: 'Submit Application', exact: true}).click(); await page.getByRole('dialog').getByRole('button', {name: 'Confirm submission', exact: true}).click(); assert.equal((await customerSubmitted).status(), 200);
  await page.screenshot({path: `${output}/customer-direct-referral-${width}.png`, fullPage: true});
  stage='employee-add-customer';await login('9000080001','InitialPass1!');await navigate('/leads');
  await page.getByRole('button',{name:'+ Add Customer',exact:true}).click();
  const intake=page.getByRole('dialog',{name:'Add Customer'});
  await intake.getByRole('button',{name:/Personal Loan/}).click();
  await intake.getByLabel('Customer mobile',{exact:true}).fill('9700059902');
  await intake.getByLabel('Full Name',{exact:true}).fill('Employee Browser Customer');
  await intake.getByLabel(/Loan Amount/).fill('100000');
  await intake.getByLabel('Customer Date of Birth',{exact:true}).fill('15/08/1998');
  await intake.getByRole('checkbox',{name:'Assign to me'}).check();
  const created=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith('/staff-customer-intake'));
  await intake.getByRole('button',{name:'Save Draft',exact:true}).click();assert.equal((await created).status(),200);await intake.waitFor({state:'hidden'});
  await checkAssistedCustomer('9700059902','1998');
  await navigate('/leads/my');await page.getByRole('button',{name:'+ Add Customer',exact:true}).waitFor();assert.equal(await page.getByRole('link',{name:'Create Lead',exact:true}).count(),1);
  await navigate('/leads/document-collection');await page.getByRole('button',{name:'+ Add Customer',exact:true}).waitFor();assert.equal(await page.getByRole('link',{name:'Create Lead',exact:true}).count(),0);
  stage = 'rule-wizard'; await login('9000000001', 'OwnerPass1!'); await navigate('/commission-rules'); await page.getByRole('button', {name: 'Create Rule Version'}).click();
  const wizard = page.getByRole('dialog'); await wizard.getByLabel('Rule Name').fill('Browser synthetic commission'); await wizard.getByLabel('Loan Product').selectOption(productId); await wizard.getByRole('button', {name: 'Continue', exact: true}).click();
  await wizard.getByLabel('Commission Calculation Amount Basis').selectOption('approved_amount');assert.equal(await wizard.getByLabel('Commission Calculation Amount Basis').inputValue(),'approved_amount');await wizard.getByLabel('Commission Calculation Amount Basis').selectOption('disbursed_amount');await wizard.getByLabel('Rate / Amount').fill('2'); await wizard.getByLabel('Effective From').fill('2020-01-01T00:00'); await wizard.getByLabel('Terms and Conditions').fill('Synthetic confirmed disbursement contract for browser checks'); await wizard.getByRole('button', {name: 'Continue', exact: true}).click(); await wizard.getByRole('button', {name: 'Confirm and Publish Version'}).click();
  await page.getByRole('heading', {name: /Browser synthetic commission/}).waitFor();
  stage = 'confirmed-disbursement'; const report = await request('/referral-partners/portal/report?origin=manual'); assert.equal(report.status, 200); const referral = report.body.data[0];
  const moved = await request(`/loan-cases/${referral.case_id}/override-stage`, {status: 'send_for_disbursement', reason: 'Synthetic browser fixture: normal loan-stage validation is covered by existing regression tests'}); assert.equal(moved.status, 200, JSON.stringify(moved.body));
  const disbursed = await request(`/loan-cases/${referral.case_id}/disburse`, {disbursed_amount: 500000, disbursed_reference: 'BROWSER-SYNTHETIC-DISB'}); assert.equal(disbursed.status, 200, JSON.stringify(disbursed.body));
  stage = 'owner-payout'; await navigate('/commission-ledger');await page.getByText('Customer: Browser Synthetic Customer | Product: Personal Loan',{exact:true}).waitFor();await page.getByText('Partner: Synthetic Partner',{exact:true}).waitFor();await page.getByText('Disbursement events and immutable calculation snapshots',{exact:true}).click();await page.getByText(/Disbursed Amount/).waitFor(); await page.getByRole('button', {name: 'Approve Pending Balance'}).click(); await page.getByRole('dialog').getByLabel('Authorization Reason').fill('Verified synthetic bank disbursement'); await page.getByRole('dialog').getByRole('button', {name: 'Confirm and Record'}).click();
  await page.getByRole('button', {name: 'Record Confirmed Payment'}).click(); const payment = page.getByRole('dialog'); await payment.getByLabel('Payment Amount (INR)').fill('1000'); await payment.getByLabel('Bank / Payment Reference').fill('BROWSER-SYNTHETIC-PAY'); await payment.getByLabel('Payment Date').fill('2020-01-01T10:00'); await payment.getByLabel(/I confirm that payment was completed/).check(); await payment.getByRole('button', {name: 'Confirm and Record'}).click(); await page.getByText(/BROWSER-SYNTHETIC-PAY/).waitFor();
  await page.screenshot({path: `${output}/owner-partial-payment-${width}.png`, fullPage: true});
  stage = 'partner-statement'; await login('9700030001', 'PartnerPass1!'); await navigate('/referral-portal/payouts'); await page.getByText(/BROWSER-SYNTHETIC-PAY/).waitFor(); assert.equal(await page.getByRole('button', {name: 'Record Confirmed Payment'}).count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false); assert.deepEqual(errors, []);
  stage = 'rejected-kyc'; await login('9700030002', 'PartnerPass1!'); await navigate('/referral-portal/kyc'); await page.getByText('Owner review: Synthetic PAN mismatch', {exact: true}).waitFor(); await page.screenshot({path: `${output}/rejected-kyc-${width}.png`, fullPage: true});
  stage = 'suspension'; await login('9000000001', 'OwnerPass1!'); await navigate('/referral-partners'); await page.getByRole('row').filter({hasText: '9700030001'}).getByRole('button', {name: 'Deactivate', exact: true}).click(); await page.getByRole('dialog').getByRole('button', {name: 'Deactivate', exact: true}).click(); await page.getByText('Referral Partner deactivated.', {exact: true}).waitFor();
  await login('9700030001', 'PartnerPass1!'); await page.getByText(/Your Partner account is currently suspended/).waitFor(); const denied = await request('/referral-partners/me/customer-links', {product_id: productId}); assert.equal(denied.status, 403); await page.screenshot({path: `${output}/suspended-partner-${width}.png`, fullPage: true});
  await navigate('/referral-portal/add-customer'); await page.getByText(/Customer referrals are available only after/).waitFor();
  assert.equal(await page.getByRole('button',{name:'Save Customer Draft'}).count(),0);
  assert.equal((await request('/referral-partners/me/referrals')).status,200);
  process.stdout.write(JSON.stringify({width, kyc_approved: true, manual_review_enforced: true, customer_direct_link: true, rejected_kyc: true, suspension_enforced: true, partial_payment_recorded: true, navigation_verified: true}));
} catch (error) {
  await page.screenshot({path: `${output}/failure-${width}.png`, fullPage: true}).catch(() => {}); throw new Error(`${stage}: ${error.stack}`);
} finally { await browser.close(); }
