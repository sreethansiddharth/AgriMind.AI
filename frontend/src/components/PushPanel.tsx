import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, errorMessage } from "../lib/api";
import { disablePush, enablePush, needsHomeScreen, pushPermission, pushSupported } from "../lib/push";
import { fmtDate } from "../lib/util";
import { Badge, Button, Card, ErrorNotice, Notice, Spinner, useAction } from "./ui";

type Device = {
  id: string;
  device: string;
  created_at: string;
  last_success_at: string | null;
  last_status: number | null;
  last_error: string | null;
  failures: number;
};

type TestResult = { id: string; device: string; ok: boolean; status: number | null; error: string | null };

const SETUP_FAILED = "This device could not be set up for notifications. Please try again.";
const TURN_ON_TIMEOUT_MS = 60_000;

// What this browser itself holds. The stored id alone can be left over from an earlier sign-in.
async function browserState(userId: string): Promise<{ subscribed: boolean; storedId: string | null }> {
  let storedId: string | null = null;
  try {
    storedId = localStorage.getItem(`am_push_id_${userId}`);
  } catch {
    // storage may be unavailable
  }
  let subscribed = false;
  try {
    if (pushSupported()) {
      const reg = await navigator.serviceWorker.getRegistration("/");
      subscribed = !!(await reg?.pushManager.getSubscription());
    }
  } catch {
    // treated as off; turning on registers again
  }
  return { subscribed, storedId };
}

function failureReason(status: number | null, error: string | null): string {
  if (status === 404 || status === 410) return "this device is no longer registered. Turn notifications on again on it.";
  if (status) return `the notification service refused it (code ${status}).`;
  return `it could not be sent to the notification service (${error ?? "unknown error"}).`;
}

function lastResult(d: Device): string {
  if (d.last_error) return `Last result: failed, ${failureReason(d.last_status, d.last_error)}`;
  if (d.last_success_at) return "Last result: sent";
  return "Nothing sent yet";
}

export default function PushPanel({ userId }: { userId: string }) {
  const config = useQuery({
    queryKey: ["push-config"],
    queryFn: () => api<{ enabled: boolean; public_key: string | null }>("/notifications/push/config"),
  });
  const enabled = !!config.data?.enabled;
  const devices = useQuery({
    queryKey: ["push-devices", userId],
    queryFn: () => api<{ items: Device[] }>("/notifications/push/subscriptions"),
    enabled,
    staleTime: 0,
  });
  const browser = useQuery({ queryKey: ["push-browser", userId], queryFn: () => browserState(userId), staleTime: 0 });
  const toggle = useAction();
  const test = useAction();
  const [done, setDone] = useState<string | null>(null);
  const [results, setResults] = useState<TestResult[] | null>(null);

  const refresh = () => Promise.all([browser.refetch(), devices.refetch()]);

  const items = devices.data?.items ?? [];
  const thisId = browser.data?.subscribed ? browser.data.storedId : null;
  const state = needsHomeScreen() ? "homescreen"
    : !pushSupported() ? "unsupported"
    : !enabled ? "server-off"
    : pushPermission() === "denied" ? "blocked"
    : items.some((d) => String(d.id) === thisId) ? "on"
    : "off";

  const turnOn = () => toggle.run(async () => {
    setDone(null);
    test.setError(null);
    setResults(null);
    // Called straight from the tap, so the browser may show its permission question.
    const work = enablePush(userId);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const limit = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(new Error(SETUP_FAILED)), TURN_ON_TIMEOUT_MS);
    });
    // If it still finishes after the time limit, show the real state.
    work.then(() => refresh(), () => undefined);
    try {
      await Promise.race([work, limit]);
    } finally {
      clearTimeout(timer);
    }
    await refresh();
    setDone("Phone notifications are on for this device.");
  });

  const turnOff = () => toggle.run(async () => {
    setDone(null);
    test.setError(null);
    setResults(null);
    try {
      await disablePush(userId);
    } finally {
      await refresh();
    }
    setDone("Phone notifications are off for this device.");
  });

  const sendTest = () => test.run(async () => {
    setDone(null);
    toggle.setError(null);
    setResults(null);
    const out = await api<{ results: TestResult[]; configured: boolean }>("/notifications/push/test", { method: "POST", toast: false });
    if (!out.configured) await config.refetch();
    else setResults(out.results);
    await refresh();
  });

  const STATE_TEXT = {
    homescreen: "Add AgriMind to your Home Screen first (iOS 16.4 or newer)",
    unsupported: "Phone notifications are not supported on this browser",
    "server-off": "Phone notifications are not switched on for this server yet",
    blocked: "Notifications are blocked in your browser settings",
    off: "Off for this device",
    on: "On for this device",
  };

  // The server's answer is needed before any state can be shown, except where this browser cannot do push at all.
  const localOnly = state === "homescreen" || state === "unsupported";
  const loading = config.isLoading || browser.isLoading || (enabled && devices.isLoading);
  // e.message for plain errors: enablePush explains itself, and errorMessage() would hide that.
  const toggleError = toggle.error instanceof ApiError ? errorMessage(toggle.error)
    : toggle.error instanceof Error ? toggle.error.message : null;

  return (
    <Card title="Phone notifications">
      {loading ? <Spinner /> : config.error && !localOnly ? <ErrorNotice error={config.error} /> : (
        <div className="space-y-3">
          <p className="text-sm font-semibold text-gray-900">{STATE_TEXT[state]}</p>
          {state === "off" && <Button busy={toggle.busy} onClick={turnOn}>Turn on for this device</Button>}
          {state === "on" && <Button variant="secondary" busy={toggle.busy} onClick={turnOff}>Turn off for this device</Button>}
          {done && <Notice tone="success">{done}</Notice>}
          {toggleError && <Notice tone="error">{toggleError}</Notice>}
          {enabled && (
            <div className="space-y-3 border-t pt-3">
              <h3 className="text-sm font-semibold text-gray-900">Your devices</h3>
              {devices.error ? <ErrorNotice error={devices.error} /> : items.length === 0 ? (
                <p className="text-sm text-gray-600">No devices have phone notifications on yet.</p>
              ) : (
                <ul className="divide-y text-sm">{items.map((d) => (
                  <li key={d.id} className="py-2">
                    <p className="font-medium">{d.device} {String(d.id) === thisId && <Badge tone="green">this device</Badge>}</p>
                    <p className="text-xs text-gray-500">Last success: {d.last_success_at ? fmtDate(d.last_success_at, true) : "never"}</p>
                    <p className="text-xs text-gray-500">{lastResult(d)}</p>
                  </li>
                ))}</ul>
              )}
              <Button variant="secondary" busy={test.busy} onClick={sendTest}>Send test notification</Button>
              {results && (results.length === 0 ? (
                <p className="text-sm text-gray-600" role="status">There are no devices to send a test to.</p>
              ) : (
                <ul className="space-y-1 text-sm" role="status">{results.map((r) => (
                  <li key={r.id}>{r.device}: {r.ok ? "sent" : `failed, ${failureReason(r.status, r.error)}`}</li>
                ))}</ul>
              ))}
              <ErrorNotice error={test.error} />
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
