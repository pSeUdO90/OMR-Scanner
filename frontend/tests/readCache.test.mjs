import test from "node:test";
import assert from "node:assert/strict";
import { createReadCache } from "../src/readCache.ts";

test("read cache deduplicates inflight reads and honors TTL", async () => {
  let now = 100;
  let calls = 0;
  const cache = createReadCache(() => now);
  const load = async () => { calls += 1; return { calls }; };

  const [first, second] = await Promise.all([
    cache.read("account-a", "/api/subjects", 30_000, load),
    cache.read("account-a", "/api/subjects", 30_000, load),
  ]);
  assert.equal(calls, 1);
  assert.deepEqual(first, second);
  assert.deepEqual(await cache.read("account-a", "/api/subjects", 30_000, load), first);
  now = 30_101;
  assert.equal((await cache.read("account-a", "/api/subjects", 30_000, load)).calls, 2);
});

test("read cache isolates account scopes, clears failed reads, and drops late values after clear", async () => {
  let calls = 0;
  const cache = createReadCache(() => 100);
  await assert.rejects(cache.read("account-a", "/api/subjects", 30_000, async () => {
    calls += 1;
    throw new Error("temporary failure");
  }), /temporary failure/);
  assert.equal(calls, 1);
  await cache.read("account-a", "/api/subjects", 30_000, async () => { calls += 1; return "a"; });
  await cache.read("account-b", "/api/subjects", 30_000, async () => { calls += 1; return "b"; });
  assert.equal(calls, 3);

  let finish;
  const pending = cache.read("account-a", "/api/layouts", 30_000, () => new Promise(resolve => { finish = resolve; }));
  cache.clear();
  finish("old");
  assert.equal(await pending, "old");
  let freshCalls = 0;
  assert.equal(await cache.read("account-a", "/api/layouts", 30_000, async () => { freshCalls += 1; return "fresh"; }), "fresh");
  assert.equal(freshCalls, 1);
});
