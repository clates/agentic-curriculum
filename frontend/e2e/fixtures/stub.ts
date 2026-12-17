import { APIRequestContext } from '@playwright/test';
import { STUB_BASE_URL } from '../llm-stub/config';

/** One call recorded by the static LLM stub (see e2e/llm-stub/server.mjs). */
export interface StubCall {
  id: number;
  at: string;
  kind: 'scaffold' | 'day' | 'bad-auth' | 'unrecognised';
  student?: string | null;
  subject?: string | null;
  grade?: string | null;
  /** scaffold only: the per-day activity count the prompt asked the model for. */
  activities?: number | null;
  day?: string;
  scenario?: string | null;
  note?: string;
}

export async function stubCalls(
  request: APIRequestContext,
  filter: { student?: string; kind?: StubCall['kind'] } = {}
): Promise<StubCall[]> {
  const qs = new URLSearchParams();
  if (filter.student) qs.set('student', filter.student);
  if (filter.kind) qs.set('kind', filter.kind);
  const res = await request.get(`${STUB_BASE_URL}/__requests?${qs}`);
  if (!res.ok()) throw new Error(`stub /__requests failed: ${res.status()}`);
  return (await res.json()).requests as StubCall[];
}

/** Calls that mean the stub (or the backend's env pinning) is misbehaving. Must always be empty. */
export async function stubProblems(request: APIRequestContext): Promise<StubCall[]> {
  const all = await stubCalls(request);
  return all.filter((c) => c.kind === 'unrecognised' || c.kind === 'bad-auth');
}
