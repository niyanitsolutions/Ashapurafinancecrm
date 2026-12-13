import assert from 'node:assert/strict';
import { chromium } from '../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs';
const seed=JSON.parse(process.env.AFS_CUSTOMER_DELETION_SEED);
const origin='http://127.0.0.1:18812';
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const contexts=[];
let stage='start',currentPage;
async function session(index){
 const context=await browser.newContext({viewport:{width:seed.width,height:1000}});contexts.push(context);
 await context.route('**/*',async route=>{
  const url=new URL(route.request().url());
  if(url.pathname.startsWith('/api/v1/')){const response=await route.fetch({url:'http://127.0.0.1:18811'+url.pathname+url.search});return route.fulfill({response});}
  if(url.origin===origin)return route.continue();return route.abort();
 });
 await context.addInitScript(token=>{if(!localStorage.getItem('afs_refresh_token'))localStorage.setItem('afs_refresh_token',token);},seed.tokens[index]);
 const page=await context.newPage();page.setDefaultTimeout(20000);return page;
}
async function noOverflow(page,region){if(region){assert.equal(await region.evaluate(element=>element.scrollWidth>element.clientWidth),false,'dialog content overflow');const box=await region.boundingBox();assert.ok(box.x>=0&&box.x+box.width<=seed.width,'dialog exceeds viewport');return;}assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'horizontal overflow');}
async function submitRequest(page,path='/portal/profile'){
 await page.goto(origin+path);
 await page.getByRole('button',{name:'Delete My Account',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'Request account deletion'});
 assert.equal(await dialog.getByRole('button',{name:'Submit deletion request'}).isDisabled(),true);
 await dialog.getByLabel('Reason (optional)').fill('Synthetic browser request');
 await dialog.getByLabel('Type DELETE to confirm your request').fill('DELETE');
 await noOverflow(page);
 await dialog.getByRole('button',{name:'Submit deletion request'}).click();
 await dialog.waitFor({state:'hidden'});await page.getByText('Pending',{exact:true}).waitFor();
}
try{
 const owner=await session(0),customer=await session(1);
 stage='default off';currentPage=customer;await customer.goto(origin+'/portal/profile');await customer.getByRole('heading',{name:'Account Settings',exact:true,level:2}).waitFor();
 assert.equal(await customer.getByRole('button',{name:'Delete My Account',exact:true}).count(),0);
 stage='all products';currentPage=customer;
 for(const product of seed.products){
  await customer.goto(origin+'/portal/applications/new');
  await customer.getByRole('button').filter({hasText:product.name}).click();
  await customer.waitForURL(/\/portal\/applications\/[a-f0-9]{24}$/);
  await customer.getByLabel(/Loan Amount/).waitFor();
  await customer.getByText(product.name,{exact:true}).waitFor();
  await noOverflow(customer);
 }
 stage='enable setting';currentPage=owner;await owner.goto(origin+'/settings/company');
 const setting=owner.getByRole('checkbox',{name:/Allow Customers to Request Account Deletion/});await setting.waitFor();
 assert.equal(await setting.isChecked(),false);await Promise.all([owner.waitForResponse(response=>response.url().endsWith('/customer-account-deletion/settings')&&response.request().method()==='PUT'&&response.ok()),setting.click()]);
 stage='profile-pending request';const pending=await session(2);currentPage=pending;await pending.goto(origin+'/portal/profile');await pending.waitForURL('**/portal/applications/new');
 if(seed.width<768)await pending.getByRole('button',{name:'Customer navigation',exact:true}).click();
 await pending.getByRole('link',{name:'Account settings',exact:true}).click();await pending.getByRole('heading',{name:'Account Settings',exact:true,level:1}).waitFor();
 await submitRequest(pending,'/portal/profile?account-settings=1');
 stage='customer request';currentPage=customer;await submitRequest(customer);
 stage='owner rejection';currentPage=owner;await owner.reload();await owner.locator('article').filter({hasText:seed.mobile}).getByRole('button',{name:'Review account deletion request',exact:true}).click();
 let dialog=owner.getByRole('dialog',{name:'Review account deletion request'});
 await dialog.getByText(seed.mobile,{exact:false}).waitFor();await dialog.getByText(/No linked records or files are erased/).waitFor();
 await dialog.getByLabel('Type DELETE to confirm the account action').fill('DELETE');
 assert.equal(await dialog.getByRole('button',{name:'Reject request',exact:true}).isDisabled(),true);
 await dialog.getByLabel('Review notes / rejection reason').fill('Synthetic rejection reason');
 await dialog.getByRole('button',{name:'Reject request',exact:true}).click();await dialog.waitFor({state:'hidden'});
 stage='resubmit';await customer.reload();await customer.getByText('Rejected',{exact:true}).waitFor();await customer.getByText('Synthetic rejection reason',{exact:true}).waitFor();await submitRequest(customer);
 stage='approve';currentPage=owner;await owner.reload();await owner.locator('article').filter({hasText:seed.mobile}).getByRole('button',{name:'Review account deletion request',exact:true}).click();
 dialog=owner.getByRole('dialog',{name:'Review account deletion request'});
 await dialog.getByLabel('Type DELETE to confirm the account action').fill('DELETE');
 await noOverflow(owner,dialog);await dialog.getByRole('button',{name:'Approve and close account',exact:true}).click();await dialog.waitFor({state:'hidden'});
 await owner.getByRole('combobox',{name:'Request status'}).selectOption('Completed');await owner.locator('article').filter({hasText:'Completed'}).waitFor();
 stage='revoked access';await customer.reload();await customer.waitForURL(/\/login/);
 stage='direct owner action';await owner.goto(origin+'/customers/'+seed.otherCustomerId);
 await owner.getByRole('button',{name:'Permanently Delete Customer Account',exact:true}).click();
 dialog=owner.getByRole('dialog',{name:'Permanently Delete Customer Account'});await dialog.getByText(/Dummy Customer 2/).waitFor();
 assert.equal(await dialog.getByRole('button',{name:'Permanently close portal account'}).isDisabled(),true);
 await dialog.getByRole('button',{name:'Cancel',exact:true}).click();await dialog.waitFor({state:'hidden'});
 console.log(JSON.stringify({width:seed.width,products:seed.products.length,result:'passed',journeys:['default off','all products','enable','request','reject','resubmit','approve','session revoked','direct action cancel','profile-pending request']}));
}catch(error){console.error('Browser stage:',stage,currentPage?.url());if(currentPage){console.error((await currentPage.locator('body').innerText()).slice(0,1800));await currentPage.screenshot({path:`frontend/node_modules/.cache/customer-deletion-${seed.width}.png`,fullPage:true});}throw error;}
finally{for(const context of contexts)await context.close();await browser.close();}
