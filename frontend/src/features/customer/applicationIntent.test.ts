import { webcrypto } from "node:crypto";
import { beforeEach, expect, it, vi } from "vitest";
import { pendingApplicationIntent } from "./applicationIntent";

beforeEach(() => {
  sessionStorage.clear();
  vi.stubGlobal("crypto", webcrypto);
});

it("retains an unresolved request across reloads without storing customer details", async () => {
  const scope = "partner:synthetic:9700050001:personal";
  const first = await pendingApplicationIntent(scope);
  vi.resetModules();
  const reloaded = await import("./applicationIntent");
  const retry = await reloaded.pendingApplicationIntent(scope);
  expect(retry.requestKey).toBe(first.requestKey);
  expect(JSON.stringify(sessionStorage)).not.toContain("9700050001");
  first.complete();
  const intentional = await reloaded.pendingApplicationIntent(scope);
  expect(intentional.requestKey).not.toBe(first.requestKey);
  first.complete(); // A stale completion must not discard a newer intent.
  expect((await reloaded.pendingApplicationIntent(scope)).requestKey).toBe(intentional.requestKey);
});

it("isolates actors and products", async () => {
  const intents = await Promise.all(["partner:a:personal", "partner:a:business", "partner:b:personal"].map(pendingApplicationIntent));
  expect(new Set(intents.map(value => value.requestKey)).size).toBe(3);
});
