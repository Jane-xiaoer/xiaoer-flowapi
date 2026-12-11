const fs = await import("node:fs/promises");
const job = JSON.parse(await fs.readFile("__JOB_PATH__", "utf8"));
const NAME = job.tab || "Flow API bridge";
const done = (o) => console.log("FLOWAPI_RESULT " + JSON.stringify(o));
try {
  const entry = (await listTaskSpaces()).find((s) => s.name === NAME);
  const task = !entry
    ? await taskSpace(NAME)
    : entry.ownership === "user"
      ? await claimTaskSpace(entry.id)
      : entry.ownership === "agentDelegatedToUser"
        ? await takeOverTaskSpace(entry.id)
        : await taskSpace(entry.id);
  const page = (await task.pages())[0] ?? (await task.adopt((await task.tabs())[0].page));
  const want = `https://flow.google.com/project/${job.project}`;
  if (!(await page.url()).startsWith(want)) await page.goto(want, { timeout: 60000 });
  const needsToken = job.calls.some((c) => c.action);
  await page.waitForFunction(
    (needsToken) => !!(window.WIZ_global_data && window.WIZ_global_data.SNlM0e) &&
      (!needsToken || (window.grecaptcha && window.grecaptcha.enterprise &&
        document.querySelector('script[src*="recaptcha/enterprise.js"]'))),
    needsToken, { timeout: 45000 });
  const results = [];
  for (const call of job.calls) {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    // page.evaluate is capped at 15 s, and a generation takes 15-40 s: start the request
    // in the page, then collect its result with short reads.
    await page.evaluate(({ call, project, id }) => {
      const slot = (window.__flowapi ||= {});
      slot[id] = { pending: true };
      (async () => {
        const w = window.WIZ_global_data;
        let body = call.body.replaceAll("ATTOKENPLACEHOLDER", encodeURIComponent(w.SNlM0e));
        if (call.action) {
          const key = [...document.querySelectorAll('script[src*="recaptcha/enterprise.js"]')]
            .map((s) => ((s.getAttribute("src") || "").match(/[?&]render=([^&]+)/) || [])[1])
            .find(Boolean);
          if (!key) return { status: 0, text: "no reCAPTCHA site key on page" };
          const token = await new Promise((res, rej) =>
            grecaptcha.enterprise.ready(() =>
              grecaptcha.enterprise.execute(key, { action: call.action }).then(res, rej)));
          body = body.replaceAll("RCTOKENPLACEHOLDER", encodeURIComponent(token));
        }
        const q = new URLSearchParams({
          rpcids: call.rpcid, "source-path": call.path || `/project/${project}`, bl: w.cfb2h, "f.sid": w.FdrFJe,
          hl: "en", _reqid: String(1000 + Math.floor(Math.random() * 9000)), rt: "c",
        });
        const r = await fetch(`/_/AiSandboxAngularFrontend/data/batchexecute?${q}`, {
          method: "POST", credentials: "include", body,
          headers: { "content-type": "application/x-www-form-urlencoded;charset=UTF-8", "x-same-domain": "1" },
        });
        return { status: r.status, text: await r.text() };
      })().then((v) => { slot[id] = v; }, (e) => { slot[id] = { status: 0, text: "page error: " + String(e) }; });
    }, { call, project: job.project, id });
    const deadline = Date.now() + 300000;
    let out;
    while (true) {
      out = await page.evaluate((id) => {
        const v = (window.__flowapi || {})[id];
        if (!v || v.pending) return null;
        delete window.__flowapi[id];
        return v;
      }, id);
      if (out) break;
      if (Date.now() > deadline) { out = { status: 0, text: "timed out waiting for Flow's reply; the request may still complete in Flow" }; break; }
      await page.waitForTimeout(1000);
    }
    results.push(out);
  }
  done({ results });
} catch (e) {
  done({ error: String(e && e.stack || e).slice(0, 1500) });
}
