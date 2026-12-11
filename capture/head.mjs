// Flow capture: block every billed request (anything carrying a reCAPTCHA token) and keep its body.
// Fill in __TAB__ (your bridge task-space name) and __PROJECT__ (a Flow project id).
// The aria-label / textbox names below match Flow's Chinese UI; change them for other UI languages.
const entry = (await listTaskSpaces()).find((s) => s.name === "__TAB__");
const task = entry.ownership === "user" ? await claimTaskSpace(entry.id) : entry.ownership === "agentDelegatedToUser" ? await takeOverTaskSpace(entry.id) : await taskSpace(entry.id);
const page = await task.newPage();
for (let i = 0; i < 3; i++) {
  try { await page.goto("https://flow.google.com/project/__PROJECT__", {timeout: 60000}); await page.waitForSelector("css=button[aria-label=\"开始生成\"]", {timeout: 30000}); break; }
  catch (e) { console.log("load retry", String(e).slice(0, 120)); await page.waitForTimeout(3000); }
}
await page.waitForTimeout(3000);
const SAFE = new Set(["nzlxg","HTrJv","Zzl0ze","jwpduf","as29s","UpteDb","maseQ"]);
await page.cdp("Fetch.enable", {patterns: [{urlPattern: "*batchexecute*", requestStage: "Request"}]});
await page.events();
const cap = [];
let stop = false;
const loop = (async () => {
  while (!stop) {
    const evs = await page.events();
    for (const e of evs) {
      if (e.method !== "Fetch.requestPaused") continue;
      const p = e.params; const u = new URL(p.request.url);
      const ids = (u.searchParams.get("rpcids") || "").split(",");
      let dec = ""; try { dec = decodeURIComponent((p.request.postData || "").replace(/\+/g, " ")); } catch {}
      const WR = new Set(["ogiZ0b","YhhmEf","eb1hJf","MZZa6b","nprQif","fZytfe","jIps6","p0UkFb","SPrCad","rqZuUc","uwAyfb"]);
      const bad = ids.some(x => x && x !== "maseQ" && (WR.has(x) || /[A-Za-z0-9_-]{500,}/.test(dec)));
      cap.push({rpcids: ids.join(","), blocked: bad, body: p.request.postData || ""});
      try { if (bad) await page.cdp("Fetch.failRequest", {requestId: p.requestId, errorReason: "BlockedByClient"});
      else await page.cdp("Fetch.continueRequest", {requestId: p.requestId}); } catch (err) { cap.push({rpcids: "ERR", blocked: false, body: String(err).slice(0,200)}); }
    }
    await new Promise(r => setTimeout(r, 100));
  }
})();
const opts = async () => page.evaluate(() => [...document.querySelectorAll('[role=option]')].map((o) => o.textContent.trim()));
async function pickOption(pred, nth = 0) {
  const o = await opts();
  const idx = o.map((t, i) => [t, i]).filter(([t]) => pred(t)).map(([, i]) => i)[nth];
  if (idx === undefined) throw new Error("no option: " + JSON.stringify(o));
  await page.evaluate((idx) => document.querySelectorAll('[role=option]')[idx].setAttribute("data-capsel", "1"), idx);
  await page.click("css=[role=option][data-capsel]", {label: "pick asset"});
  await page.evaluate(() => document.querySelectorAll('[data-capsel]').forEach(n => n.removeAttribute("data-capsel")));
}
async function typePrompt(t) {
  await page.click("loc=role:textbox[name=\"您希望创作什么？\"]", {label: "focus prompt"});
  await page.keyboard.press("End");
  await page.keyboard.type(t);
  await page.waitForTimeout(500);
}
async function submit() {
  await page.click("css=button[aria-label=\"开始生成\"]", {label: "submit (blocked)"});
  await page.waitForTimeout(8000);
}
let actionError = null;
try {
