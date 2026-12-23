import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import fs from "node:fs";

test('relay holds admission through polling and never repeats a failed write',async()=>{
  let active=0,maximum=0,writes=0;const submitted=new Set();
  const direct=async(input)=>{const request=input instanceof Request?input:new Request(new URL(input,'https://academic.jeeneetprep.in'));
    const url=new URL(request.url);
    if(request.method==='POST'){writes++;return Response.json({detail:'Unavailable'}, {status:503});}
    if(url.searchParams.get('bridge')==='result'){active--;return new Response('ok');}
    active++;maximum=Math.max(maximum,active);submitted.add(url.pathname);
    return Response.json({academic_request:url.pathname,ticket:'test'} ,{status:202});
  };
  const fetch=loadConnection(direct);
  const results=await Promise.all([1,2,3,4].map(id=>fetch(`https://academic.jeeneetprep.in/api/item/${id}`)));
  assert.equal(results.length,4);assert.equal(submitted.size,4);assert.equal(maximum,2);assert.equal(active,0);
  assert.equal((await fetch('https://academic.jeeneetprep.in/api/save',{method:'POST',body:'{}'})).status,503);assert.equal(writes,1);
});

function loadConnection(fetchImpl) {
  const context = {
    window: { fetch: fetchImpl },
    location: { hostname: "academic.jeeneetprep.in", origin: "https://academic.jeeneetprep.in" },
    document: { readyState: "loading", addEventListener() {}, createElement: () => ({ setAttribute() {}, style: {}, append() {}, hidden: false, textContent: "" }), body: { append() {} } },
    Request, Headers, URL, Response, AbortController, DOMException, setTimeout, clearTimeout,
    setInterval() {}, console,
  };
  vm.runInNewContext(fs.readFileSync(new URL("../public/academic-connection.js", import.meta.url), "utf8"), context);
  return context.window.fetch;
}

test("academic relay admits at most two concurrent reads and leaves writes one-shot", async () => {
  let active = 0, maximum = 0, sequence = 0;
  const direct = async request => {
    if (request.method === "POST") return new Response("saved", { status: 201 });
    active += 1; maximum = Math.max(maximum, active);
    const id = "request-" + (++sequence);
    await new Promise(resolve => setTimeout(resolve, 12));
    active -= 1;
    return new Response("ok-" + id, { status: 200 });
  };
  const fetch = loadConnection(direct);
  await Promise.all([1, 2, 3, 4].map(() => fetch("https://academic.jeeneetprep.in/api/subjects")));
  assert.ok(maximum <= 2, "read admission reached " + maximum + " concurrent calls");
  assert.equal((await fetch("https://academic.jeeneetprep.in/api/subjects", { method: "POST", body: "{}", headers: { "content-type": "application/json" } })).status, 201);
});

test("queued reads reject on abort", async () => {
  const releases = [];
  const direct = async request => {
    if (request.method === "POST") return new Response("saved", { status: 201 });
    await new Promise(resolve => { releases.push(resolve); });
    return new Response("ok", { status: 200 });
  };
  const fetch = loadConnection(direct);
  const first = fetch("https://academic.jeeneetprep.in/api/a");
  const second = fetch("https://academic.jeeneetprep.in/api/b");
  const controller = new AbortController();
  const queued = fetch("https://academic.jeeneetprep.in/api/c", { signal: controller.signal });
  controller.abort();
  await assert.rejects(queued, error => error?.name === "AbortError");
  releases.splice(0).forEach(resolve => resolve());
  await Promise.allSettled([first, second]);
});
