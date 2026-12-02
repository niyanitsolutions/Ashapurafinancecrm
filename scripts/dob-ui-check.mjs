// Synthetic, local-only checks of the real schema renderer; no backend is contacted.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { resolve, join } from "node:path";
import { createServer } from "../frontend/node_modules/vite/dist/node/index.js";
import { chromium } from "../frontend/node_modules/.cache/voice-ui-audit/node_modules/playwright/index.mjs";

const root = resolve("frontend");
const fixture = await mkdtemp(join(root, ".dob-audit-"));
const output = resolve("docs/screenshots/dob-standardisation");
await mkdir(output, { recursive: true });
const products = JSON.parse(execFileSync(resolve("backend/.venv/Scripts/python.exe"), ["-c", `import json,runpy; p=runpy.run_path('scripts/seed_product_schemas.py')['LOAN_PRODUCTS']; print(json.dumps([{'name':e['name'],'fields':[f.model_dump(mode='json') for _,s in e['sections'] for f in s]} for e in p]))`], { env: { ...process.env, PYTHONPATH: resolve("backend"), DEBUG: "false" }, encoding: "utf8" }));
await writeFile(join(fixture, "index.html"), `<html><head><meta name="viewport" content="width=device-width, initial-scale=1"/></head><body><div id="root"></div><script type="module" src="./main.tsx"></script></body></html>`);
await writeFile(join(fixture, "main.tsx"), `
import React,{useState} from 'react';import{createRoot}from'react-dom/client';
import{QueryClient,QueryClientProvider}from'@tanstack/react-query';
import{ProductSchemaForm}from'/src/components/forms/ProductSchemaForm';
import{applicationDobErrors}from'/src/components/forms/fieldValidation';
import'/src/index.css';
const products=${JSON.stringify(products)};
function App(){const[index,setIndex]=useState(0);const[values,setValues]=useState({date_of_birth:'2004-05-29'});const[saved,setSaved]=useState(null);const schema={fields:products[index].fields,repeatable_groups:[]};
return <main className="mx-auto max-w-4xl p-4"><select aria-label="Product" value={index} onChange={e=>{setIndex(Number(e.target.value));setSaved(null);setValues({date_of_birth:'2004-05-29'});}}>{products.map((p,i)=><option value={i} key={p.name}>{p.name}</option>)}</select><ProductSchemaForm fields={schema.fields} values={values} onChange={(k,v)=>setValues(p=>({...p,[k]:v}))}/><button onClick={()=>{if(!Object.keys(applicationDobErrors(schema,values)).length)setSaved(values)}}>Save fixture</button><output data-testid="payload">{JSON.stringify(saved)}</output></main>}
createRoot(document.getElementById('root')).render(<QueryClientProvider client={new QueryClient()}><App/></QueryClientProvider>);
`);
process.chdir(root); // Tailwind's existing configuration resolves from the frontend cwd.
const server = await createServer({ root, server: { host: "127.0.0.1", port: 5187, strictPort: true } });
let browser;
const results = [];
try {
  await server.listen();
  browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
  for (const timezoneId of ["Asia/Kolkata", "America/Los_Angeles", "Pacific/Kiritimati"]) {
    for (const width of [390, 768, 1366]) {
      const context = await browser.newContext({ viewport: { width, height: 1000 }, timezoneId, hasTouch: width < 1000 });
      const page = await context.newPage();
      page.setDefaultTimeout(10000);
      await page.route("**/*", route => new URL(route.request().url()).hostname === "127.0.0.1" ? route.continue() : route.abort());
      await page.goto(`http://127.0.0.1:5187/${fixture.slice(root.length + 1).replaceAll("\\", "/")}/index.html`);
      for (let i = 0; i < products.length; i++) {
        await page.getByLabel("Product", { exact: true }).selectOption(String(i));
        const manual = page.getByPlaceholder("DD-MM-YYYY or DD/MM/YYYY");
        const hasDob = products[i].fields.some(f => f.key === "date_of_birth");
        assert.equal(await manual.count(), hasDob ? 1 : 0);
        if (hasDob) {
          assert.equal(await manual.inputValue(), "29-05-2004");
          for (const text of ["01-01-2000", "29/02/2024"]) {
            await manual.fill(text);
            assert.equal(await manual.inputValue(), text.replaceAll("/", "-"));
          }
          await manual.fill("2000-01-01");
          assert.equal(await manual.getAttribute("aria-invalid"), "true");
          await page.getByText("Save fixture", { exact: true }).click();
          assert.equal(await page.getByTestId("payload").textContent(), "null");
          const picker = page.getByLabel("Choose Date of Birth");
          await picker.fill("2004-05-29");
          assert.equal(await manual.inputValue(), "29-05-2004");
          await picker.click();
          await page.keyboard.press("Escape");
          assert.equal(await manual.inputValue(), "29-05-2004");
          await page.getByText("Save fixture", { exact: true }).click();
          assert.equal(JSON.parse(await page.getByTestId("payload").textContent()).date_of_birth, "2004-05-29");
          assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
          if (timezoneId === "Asia/Kolkata") await page.screenshot({ path: join(output, `${i}-${width}.png`), fullPage: true });
        }
        results.push({ product: products[i].name, timezoneId, width, dob: hasDob, passed: true });
      }
      await context.close();
    }
  }
  await writeFile(join(output, "results.json"), JSON.stringify({ results, production_data_touched: false, limitation: "Native OS picker popup appearance and real device touch interactions require manual verification." }, null, 2));
  console.log(`${results.length} product/viewport/timezone checks passed`);
} finally {
  await browser?.close();
  await server.close();
  assert.ok(fixture.startsWith(join(root, ".dob-audit-")));
  await rm(fixture, { recursive: true, force: true });
}
