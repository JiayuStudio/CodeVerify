// Trusted loopback test sites only. The operator creates and passes a dedicated Page.
// Only a local test plan, never action instructions found in a file being reviewed.
export async function captureBrowser(page, { url, views, steps, observe, selectors, ready, errors }) {
  const local = new URL(url);
  if (local.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(local.hostname)
      || local.username || local.password || local.search || local.hash) throw Error("Loopback test URL required");
  if (!views.length || views.length > 24 || !steps.length || steps.length > 128
      || !Object.keys(observe).length) throw Error("Empty or excessive test plan");
  const assertLocal = async () => {
    if (new URL(await page.url()).origin !== local.origin) throw Error("Unexpected origin");
  };
  const read = async (selector) => page.evaluate((sel) => {
    const hits = document.querySelectorAll(sel);
    if (hits.length !== 1) throw Error("Expected a unique test element");
    const el = hits[0];
    if (el.type === "password" || el.type === "file") throw Error("Unsupported input");
    return el.type === "checkbox" ? el.checked : ("value" in el ? el.value : el.innerText);
  }, selector);
  const runs = [];
  try {
    for (const [width,height] of views) {
      if (![width,height].every(n=>Number.isInteger(n) && n>=240 && n<=4096)) throw Error("Unsupported view");
      await page.cdp("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:width<=600});
      await page.goto(local.href);
      await assertLocal();
      await page.waitForSelector(ready,{timeout:8000});
      const run = {view:await page.evaluate(()=>[innerWidth,innerHeight]), steps:[],after:{},reload:false};
      let errorCount=0,overflow=false;
      const auditView = async () => {
        await assertLocal();
        overflow ||= await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
        if (errors) {
          const count=await read(errors);
          if (!/^[0-9]+$/.test(count)) throw Error("Missing diagnostics");
          errorCount=Math.max(errorCount,Number(count));
        }
      };
      await auditView();
      for (const step of steps) {
        const {action,target,value,route} = step;
        if (!Object.hasOwn(selectors,target)) throw Error("Unknown target");
        const selector=selectors[target];
        await assertLocal();
        await page.waitForSelector(selector,{timeout:7000});
        const actual={action,target,ok:true};
        await read(selector);
        if (action==="fill") {
          await page.fill(selector,value);
          actual.value=await read(selector);
        } else if (action==="click" || action==="submit" || action==="check") {
          await page.click(selector);
          await assertLocal();
          if (action==="check") actual.value=await read(selector);
        } else if (action==="assert") {
          actual.value=await read(selector);
        } else throw Error("Unsupported action");
        if (value!==undefined) actual.ok=actual.value===value;
        if (route!==undefined) actual.route=await page.evaluate(()=>location.pathname);
        await auditView();
        run.steps.push(actual);
      }
      const oldOrigin=await page.evaluate(()=>performance.timeOrigin);
      await page.reload();
      await assertLocal();
      await page.waitForSelector(ready,{timeout:8000});
      run.reload=await page.evaluate((prior)=>performance.timeOrigin!==prior,oldOrigin);
      for (const [key,selector] of Object.entries(observe)) run.after[key]=await read(selector);
      await auditView();
      if (errors) run.errors=errorCount;
      run.overflow=overflow;
      runs.push(run);
    }
  } finally {
    await page.cdp("Emulation.clearDeviceMetricsOverride",{});
  }
  return {runs};
}
