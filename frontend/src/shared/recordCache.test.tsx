import { act, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider, useQuery, focusManager } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { recordPagePolicy, useRecordCacheEvents } from "./recordCache";

it("reuses exact-scope rows immediately, revalidates in background and isolates users/filters", async () => {
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  let resolve!: (value:string)=>void;
  const request=vi.fn().mockResolvedValueOnce("Original row").mockImplementation(()=>new Promise<string>(done=>{resolve=done;}));
  function Page({user="employee-a",filter=""}) {
    const query=useQuery({...recordPagePolicy,queryKey:["crm-records",user,"leads",filter],queryFn:request});
    return <p>{query.data ?? "Loading"}</p>;
  }
  function Events(){useRecordCacheEvents();return null;}
  const tree=(page:React.ReactNode)=><QueryClientProvider client={client}><Events/>{page}</QueryClientProvider>;
  const view=render(tree(<Page/>)); await screen.findByText("Original row");
  view.rerender(tree(null)); view.rerender(tree(<Page/>));
  expect(screen.getByText("Original row")).toBeInTheDocument();
  await waitFor(()=>expect(request).toHaveBeenCalledTimes(2));
  await act(async()=>resolve("Updated row")); await screen.findByText("Updated row");
  view.rerender(tree(<Page filter="other"/>)); expect(screen.queryByText("Updated row")).not.toBeInTheDocument();
  view.rerender(tree(<Page user="employee-b"/>)); expect(screen.queryByText("Updated row")).not.toBeInTheDocument();
  act(()=>window.dispatchEvent(new Event("afs-session-changed")));
  expect(client.getQueryData(["crm-records","employee-a","leads",""])).toBeUndefined();
  view.unmount(); client.clear();
});

it("invalidates inactive relevant pages after writes without refetching unrelated queries", async () => {
  const client=new QueryClient();
  client.setQueryData(["crm-records","employee","leads"],"row");
  client.setQueryData(["daily-operations","employee","issues"],"issue");
  client.setQueryData(["unrelated"],"leave alone");
  function Events(){useRecordCacheEvents();return null;}
  const view=render(<QueryClientProvider client={client}><Events/></QueryClientProvider>);
  act(()=>window.dispatchEvent(new Event("afs-records-changed")));
  await waitFor(()=>expect(client.getQueryState(["crm-records","employee","leads"])?.isInvalidated).toBe(true));
  expect(client.getQueryState(["daily-operations","employee","issues"])?.isInvalidated).toBe(true);
  expect(client.getQueryState(["unrelated"])?.isInvalidated).toBe(false);
  view.unmount();client.clear();
});

it("pauses hidden polling, revalidates on focus, and never overlaps a slow poll", async()=>{
  vi.useFakeTimers(); const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  let finish!:(value:string)=>void;
  const request=vi.fn().mockResolvedValueOnce("First").mockImplementation(()=>new Promise<string>(resolve=>{finish=resolve;}));
  function Page(){const query=useQuery({...recordPagePolicy,queryKey:["crm-records","poll"],queryFn:request});return <p>{query.data ?? "Loading"}</p>;}
  const view=render(<QueryClientProvider client={client}><Page/></QueryClientProvider>);
  try {
    await act(async()=>{await vi.advanceTimersByTimeAsync(1);});expect(request).toHaveBeenCalledTimes(1);
    act(()=>focusManager.setFocused(false));await act(async()=>{await vi.advanceTimersByTimeAsync(60_001);});expect(request).toHaveBeenCalledTimes(1);
    await act(async()=>{focusManager.setFocused(true);await vi.advanceTimersByTimeAsync(1);});expect(request).toHaveBeenCalledTimes(2);
    await act(async()=>{await vi.advanceTimersByTimeAsync(60_001);});expect(request).toHaveBeenCalledTimes(2);
    await act(async()=>{finish("Fresh");await vi.advanceTimersByTimeAsync(1);});expect(screen.getByText("Fresh")).toBeInTheDocument();
  } finally {view.unmount();client.clear();focusManager.setFocused(undefined);vi.useRealTimers();}
});
