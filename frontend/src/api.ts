import {useEffect, useState} from 'react';

export type Label = 'positive' | 'neutral' | 'negative';
export type Company = {symbol: string; name: string; exchange: string};
export type Article = {id: number; headline: string; url: string | null; source: string; published_at: string; label: Label; confidence: number};
export type Trend = {date: string; score: number | null; count: number; moving_average: number | null};
export type Dashboard = {company: Company; source: string; model: string; total: number; score: number | null; distribution: Record<Label, number>; trends: Trend[]; last_refresh: string | null; stale: boolean; warning: string | null};
export type Run = {id: number; status: 'running' | 'completed' | 'failed'; error: string | null};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/api/v1' + path, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`);
  }
  return response.json();
}

export function write<T>(path: string, body?: unknown) {
  return api<T>(path, {method: 'POST', headers: {'X-FinPulse': 'local', 'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body)});
}

export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{path: string | null; data?: T; error?: string}>({path: null});
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    api<T>(path, {signal: controller.signal}).then(data => setState({path, data}), error => {
      if (!controller.signal.aborted) setState({path, error: error.message});
    });
    return () => controller.abort();
  }, [path, revision]);
  return {...(state.path === path ? state : {}), reload: () => setRevision(value => value + 1)};
}
