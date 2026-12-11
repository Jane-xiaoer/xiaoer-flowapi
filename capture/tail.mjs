} catch (e) { actionError = String(e).slice(0, 800); }
finally { stop = true; await loop; await page.cdp("Fetch.disable"); await page.close(); }
const fs = await import("node:fs/promises");
await fs.writeFile(OUTFILE, JSON.stringify(cap, null, 1));
console.log({actionError}, cap.map(c => ({rpcids: c.rpcids, blocked: c.blocked, len: c.body.length})));
