import { APIRequestContext, expect } from '@playwright/test';
import { execFileSync } from 'child_process';
import { resolve } from 'path';

export const BACKEND =
  process.env.BACKEND_URL ?? `http://localhost:${process.env.E2E_BACKEND_PORT ?? 8182}`;
const DB_FILE = process.env.PLAYWRIGHT_DB_FILE ?? '/tmp/playwright-test.db';
const PROJECT_ROOT = resolve(__dirname, '../../..');

function seedScript(cmd: string, ...args: string[]): string {
  try {
    return execFileSync(
      `${PROJECT_ROOT}/venv/bin/python`,
      [`${PROJECT_ROOT}/scripts/e2e_seed.py`, cmd, ...args],
      {
        stdio: 'pipe',
        env: { ...process.env, CURRICULUM_DB_PATH: DB_FILE },
        encoding: 'utf-8',
      }
    );
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    throw new Error(`seedScript "${cmd}" failed: ${msg}`);
  }
}

export async function createStudent(
  request: APIRequestContext,
  id: string,
  opts: { name: string; birthday: string; stubScenario?: string }
): Promise<void> {
  // parent_notes appears verbatim in every LLM prompt. The stub reads `e2e-student:<id>` to
  // attribute recorded calls to this student (specs run in parallel and share one stub), and
  // `e2e-stub:<scenario>` (e.g. `broken-day=Wednesday`) to pick a canned scenario.
  const parentNotes = [`e2e-student:${id}`, opts.stubScenario && `e2e-stub:${opts.stubScenario}`]
    .filter(Boolean)
    .join(' ');
  const res = await request.post(`${BACKEND}/students`, {
    data: {
      student_id: id,
      metadata: { name: opts.name, birthday: opts.birthday },
      plan_rules: { parent_notes: parentNotes },
    },
  });
  // 400 = already exists (idempotent — retries are safe)
  if (!res.ok() && res.status() !== 400) {
    // Parallel workers each run a describe's beforeAll. Two creating the same student at once
    // race in the backend's check-then-insert and the loser gets a 500 (UNIQUE constraint)
    // instead of a 400. If the student exists now, the goal was met.
    const exists = (await request.get(`${BACKEND}/student/${id}`)).ok();
    if (!exists) {
      throw new Error(`createStudent failed: ${res.status()} ${await res.text()}`);
    }
  }
}

export async function createPacket(
  _request: APIRequestContext,
  studentId: string,
  packetId: string
): Promise<{ packet_id: string }> {
  // Packet creation requires DB-level seeding because the HTTP endpoint
  // does not accept pre-formed packet IDs; use e2e_seed.py directly.
  seedScript('create_packet', studentId, packetId);
  return { packet_id: packetId };
}

export async function submitFeedback(
  request: APIRequestContext,
  studentId: string,
  packetId: string,
  ratings: { mastery: string; quantity: number }
): Promise<void> {
  const res = await request.post(
    `${BACKEND}/students/${studentId}/weekly-packets/${packetId}/feedback`,
    {
      data: {
        mastery_feedback: { overall: ratings.mastery },
        quantity_feedback: ratings.quantity,
      },
    }
  );
  if (!res.ok()) {
    throw new Error(`submitFeedback failed: ${res.status()} ${await res.text()}`);
  }
}

/**
 * Wait until the background trio generator has finished a child's plans: the usage ledger holds
 * one scaffold row and five lesson rows per subject (a row is written when its model call
 * returns), and a generated packet exists beyond the `seeded` ones the test created. The three
 * subjects share one packet, so the packet check is true after the first save; the ledger rows
 * are what prove every call finished, and the packet check catches a save that fails for all.
 */
export async function waitForGeneratedPlans(
  request: APIRequestContext,
  studentId: string,
  { seeded = 1, subjects = 3 }: { seeded?: number; subjects?: number } = {}
): Promise<void> {
  await expect
    .poll(
      async () => {
        const usage = llmUsage(studentId).filter((u) => u.status === 'ok');
        const done =
          usage.filter((u) => u.task === 'scaffold').length === subjects &&
          usage.filter((u) => u.task === 'lesson').length === subjects * 5;
        if (!done) return false;
        const res = await request.get(`${BACKEND}/students/${studentId}/weekly-packets`);
        return res.ok() && ((await res.json()).items as unknown[]).length > seeded;
      },
      { timeout: 60_000, message: `${studentId}: trio generation did not finish` }
    )
    .toBe(true);
}

export function backdateFeedback(packetId: string, isoTimestamp: string): void {
  seedScript('backdate_feedback', packetId, isoTimestamp);
}

/** Give the child a progress record: two skills going well, one shaky, one needing work. */
export function seedProgress(studentId: string): void {
  seedScript('set_progress', studentId);
}

/** Seed the child's week plan in a given loop state: awaiting_feedback, outlining, awaiting_pick,
 * authoring, ready, printed or expired. */
// The default week is far in the future so the seeded plan is always the child's latest, even if a
// parallel spec's page load already created a plan for the real upcoming week.
export function seedPlan(studentId: string, status: string, weekStart = '2099-01-05'): void {
  seedScript('create_plan', studentId, status, weekStart);
}

/** The server finishes writing the child's week (authoring -> ready), as the author job does. */
export function finishWriting(studentId: string, packetId: string): void {
  seedScript('finish_writing', studentId, packetId);
}

/** Seed a finished structured week with ten check-by-check prompts for the child. */
export function seedWeek(studentId: string, packetId: string, weekOf?: string): void {
  seedScript('create_week', studentId, packetId, ...(weekOf ? [weekOf] : []));
}

/** Mark a seeded week as checked in (a stored feedback row), with no follow-on plan generation. */
export function seedCheckIn(studentId: string, packetId: string): void {
  seedScript('check_in', studentId, packetId);
}

export interface LlmUsageRow {
  task: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number | null;
  status: string;
}

/** Rows the backend's usage ledger wrote for one student (no prompt text is ever stored). */
export function llmUsage(studentId: string): LlmUsageRow[] {
  return JSON.parse(seedScript('llm_usage', studentId)) as LlmUsageRow[];
}
