import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
const home = process.env.CLVFORGE_QA_URL ?? 'http://127.0.0.1:58119';
const targets = await (await fetch((process.env.CLVFORGE_CHROME_DEBUG ?? 'http://127.0.0.1:9228') + '/json/list')).json();
const ws = new WebSocket(targets.find(target => target.type === 'page').webSocketDebuggerUrl);
await new Promise(resolve => ws.addEventListener('open', resolve, {once:true}));
const pending = new Map();
const consoleErrors = [];
const networkFailures = [];
let id = 0;
function cdp(method, params = {}) {
  return new Promise((resolve, reject) => {
    const key = ++id;
    pending.set(key, {resolve, reject});
    ws.send(JSON.stringify({id:key, method, params}));
  });
}
ws.addEventListener('message', event => {
  const message = JSON.parse(event.data);
  if (message.id) {
    const call = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) call.reject(Error(message.error.message));
    else call.resolve(message.result);
  }
  if (message.method === 'Runtime.exceptionThrown') consoleErrors.push(message.params.exceptionDetails.text);
  if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error')
    consoleErrors.push(message.params.args.map(arg => arg.value ?? arg.description).join(' '));
  if (message.method === 'Network.loadingFailed' && !message.params.canceled)
    networkFailures.push(message.params.errorText);
  if (message.method === 'Network.responseReceived' && message.params.response.status >= 400)
    networkFailures.push(message.params.response.status + ' ' + message.params.response.url);
  if (message.method === 'Fetch.requestPaused') {
    if (message.params.request.url.includes('portfolio-kpis')) {
      cdp('Fetch.fulfillRequest', {requestId:message.params.requestId,responseCode:503,responseHeaders:[{name:'Content-Type',value:'application/json'}],body:'e30='});
    } else cdp('Fetch.continueRequest', {requestId:message.params.requestId});
  }
});
async function evaluate(expression) {
  const res = await cdp('Runtime.evaluate', {expression, returnByValue:true, awaitPromise:true});
  if (res.exceptionDetails) throw Error(res.exceptionDetails.exception?.description ?? res.exceptionDetails.text);
  return res.result.value;
}
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function wait(expression) {
  for (let i=0;i<100;i++) {
    if (await evaluate(expression)) return;
    await sleep(120);
  }
  throw Error("Timed out: " + expression + ": " + await evaluate("document.body.innerText.slice(-400)"));
}
const out = path.join(process.cwd(),'docs','screenshots');
await fs.mkdir(out, {recursive:true});
async function screenshot(name) {
  const {data} = await cdp('Page.captureScreenshot', {format:'png', captureBeyondViewport:false});
  await fs.writeFile(path.join(out, name+'.png'), Buffer.from(data,'base64'));
}
async function go(page, heading, charts=0) {
  await evaluate('location.hash = '+JSON.stringify(page));
  await wait(`document.querySelector("h1")?.textContent === ${JSON.stringify(heading)}`);
  if (charts) await wait(`document.querySelectorAll(".js-plotly-plot").length === ${charts}`);
  assert(await evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Viewport overflow on '+page);
  assert(await evaluate('document.querySelectorAll("nav [aria-current=page]").length === 1'));
}
await cdp('Runtime.enable');
await cdp('Emulation.setFocusEmulationEnabled',{enabled:true});
await cdp('Page.enable');
await cdp('Network.enable');
try {
  for (const [width,height] of [[1440,1000],[768,1000],[390,844]]) {
    await cdp('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width===390});
    await cdp('Page.navigate',{url:home+'/#overview'});
    await cdp('Page.reload',{ignoreCache:true});
    await wait('document.querySelector("h1")?.textContent === "Revenue portfolio"');
    await wait('document.querySelectorAll(".js-plotly-plot").length === 2');
    await wait('document.querySelectorAll("#portfolio-customers tbody tr").length === 8');
    await wait('document.documentElement.scrollWidth <= innerWidth');
    assert(await evaluate('!document.querySelector(".chart .state")'), 'Chart loading state should clear');
    if (width !== 768) await screenshot('portfolio-'+width);
    await go('customers','Customer explorer');
    await wait('document.querySelectorAll("#customer-table tbody tr").length === 20');
    await evaluate('document.querySelector("[data-next]").click()');
    await wait('document.querySelector(".pagination p")?.textContent.includes("Page 2")');
    await evaluate('document.querySelector("[data-prev]").click()');
    await wait('document.querySelector(".pagination p")?.textContent.includes("Page 1")');
    const alias = await evaluate('document.querySelector("[data-index]").textContent');
    await evaluate(`document.querySelector("[name=search]").value = ${JSON.stringify(alias)}; document.querySelector("form").requestSubmit()`);
    await wait('document.querySelectorAll("#customer-table tbody tr").length === 1');
    await evaluate('document.querySelector("[data-index]").focus()');
    await cdp('Input.dispatchKeyEvent',{type:'rawKeyDown',key:' ',code:'Space',windowsVirtualKeyCode:32});
    await cdp('Input.dispatchKeyEvent',{type:'keyUp',key:' ',code:'Space',windowsVirtualKeyCode:32});
    await wait('document.querySelector("#customer-detail h2")?.textContent.startsWith("CID-")');
    assert(await evaluate('document.querySelector("#customer-detail").textContent.includes("Dec 31, 2025")'));
    await evaluate('document.querySelector("#close-customer").click()');
    assert(await evaluate('document.querySelector("#customer-detail").hidden && document.activeElement.matches("[data-index]")'));
    await evaluate('document.querySelector("[type=reset]").click()');
    await wait('document.querySelectorAll("#customer-table tbody tr").length === 20');
    await evaluate('document.querySelector("[name=segment]").selectedIndex=1; document.querySelector("[name=sort]").value="clv_asc"; document.querySelector("form").requestSubmit()');
    await wait('document.querySelectorAll("#customer-table tbody tr").length > 1');
    assert(await evaluate('Number(document.querySelectorAll("#customer-table tbody tr")[0].cells[3].textContent.replaceAll(",","")) <= Number(document.querySelectorAll("#customer-table tbody tr")[1].cells[3].textContent.replaceAll(",",""))'));
    await evaluate('document.querySelector("[name=segment]").value=""; document.querySelector("[name=churn_risk]").value="high"; document.querySelector("form").requestSubmit()');
    await wait('document.querySelectorAll("#customer-table tbody tr").length > 0 && Array.from(document.querySelectorAll("#customer-table tbody tr")).every(row => row.cells[5].textContent === "high")');
    await evaluate('document.querySelector("[name=search]").value="nonexistent"; document.querySelector("form").requestSubmit()');
    await wait('document.querySelector("#customer-table").textContent.includes("No customers match")');
    await go('cohorts','Cohort analysis',1);
    await evaluate('document.querySelector("#cohort-measure").value="revenue"; document.querySelector("#cohort-measure").dispatchEvent(new Event("change"));');
    await wait('document.querySelector("#cohort-chart-title")?.textContent === "Realized revenue by cohort"');
    await wait('document.querySelector("#cohort-chart").data?.[0].hovertemplate.includes("Revenue:")');
    await evaluate('scrollTo(0,0)');
    if (width === 768) await screenshot('cohorts-'+width);
    await go('segments','Customer segments',1);
    await wait('document.querySelectorAll("tbody tr").length > 0');
    await go('models','Models and methodology');
    assert(await evaluate('document.querySelector("main").textContent.includes("undiscounted")'));
    assert(await evaluate('getComputedStyle(document.querySelector("nav a")).color !== getComputedStyle(document.querySelector("nav a")).backgroundColor'));
    console.log(width, 'px: five pages, four chart types, customer filter/sort/pagination, keyboard detail, no page overflow');
  }
  assert.deepEqual(consoleErrors,[]);
  assert.deepEqual(networkFailures.filter(item => !item.includes('favicon.ico')),[]);
  await cdp('Fetch.enable',{patterns:[{urlPattern:'*portfolio-kpis'}]});
  await evaluate('location.hash = "overview"');
  await wait('document.querySelector("[role=alert] button")?.textContent === "Retry"');
  await cdp('Fetch.disable');
  await evaluate('document.querySelector("[role=alert] button").click()');
  await wait('document.querySelectorAll(".js-plotly-plot").length === 2');
  console.log('Intentional HTTP 503 displayed a retry and recovered. No unexpected browser errors or failed requests.');
} finally {
  console.log('Console errors:', consoleErrors);
  console.log('Network failures:', networkFailures);
  ws.close();
}
