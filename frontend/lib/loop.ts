import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '@/lib/api';

/** The loop console's API (src/loop_admin.py). An operator tool: it speaks in loop terms. */

export interface LoopStep {
  key: string;
  label: string;
  actor: 'parent' | 'system';
  state: 'done' | 'current' | 'todo' | 'expired';
}

export interface LoopAction {
  id: string;
  label: string;
  enabled: boolean;
  why_not: string;
}

export interface LoopJob {
  id: number;
  kind: string;
  state: string;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
}

export interface LoopSkill {
  id: string;
  subject: string;
  description: string;
}

export interface LoopIdea {
  option_id: string;
  title: string;
  hook: string;
  topic: string | null;
  activities: string | null;
  effort: string | null;
  skill_names: string[];
  skills: LoopSkill[];
}

export interface LoopWeek {
  plan_id: string;
  week_start: string;
  status: string;
  picked_title: string | null;
  packet_id: string | null;
  /** Written, but the fact check left a wrong statement: an admin must release it. */
  held: boolean;
  /** Written, but its fact check did not run. */
  facts_unchecked: boolean;
}

export interface HeldWeek {
  plan_id: string;
  week_start: string;
  /** A newer week has replaced it, so it can be dropped instead of released. */
  can_dismiss: boolean;
}

export interface ReviewFlag {
  level: 'warn' | 'info';
  message: string;
}

export interface ReviewDay {
  day: string;
  title: string;
  skills: { id: string; subject: string }[];
  kinds: string[];
  words: number;
  passage_grade: number | null;
  prompt_grade: number | null;
}

export interface WeekReview {
  plan_id: string;
  week_start: string;
  status: string;
  title: string;
  grade: number;
  word_budget: number;
  verdict: string;
  days: ReviewDay[];
  skills: (LoopSkill & { days: string[] })[];
  subjects: string[];
  prep_checks: number;
  flags: ReviewFlag[];
  documents: { doc: string; label: string; url: string }[];
  run: {
    status: string | null;
    model: string | null;
    cost_usd: number | null;
    wall_s: number | null;
    repairs: number | null;
    prompt_version: string | null;
    final_errors: string[];
  } | null;
}

export interface LoopPlan {
  plan_id: string;
  week_start: string;
  status: string;
  picked_option: string | null;
  packet_id: string | null;
  held: boolean;
  facts_unchecked: boolean;
  outlines: LoopIdea[];
  jobs: LoopJob[];
}

export interface LoopChild {
  student_id: string;
  name: string;
  grade: number | null;
  demo: boolean;
  plan: LoopPlan | null;
  weeks: LoopWeek[];
  held_weeks: HeldWeek[];
  steps: LoopStep[];
  actions: LoopAction[];
}

export interface LoopQueue {
  counts: Record<string, number>;
  ready_now: number;
  running: number;
  worker_may_be_down: boolean;
  dead: { id: number; kind: string; attempts: number; last_error: string | null }[];
}

export interface LoopFamily {
  family_id: string;
  name: string;
  own: boolean;
  children: LoopChild[];
}

export interface LoopOverview {
  loop_switch: boolean;
  /** Every family with children, the admin's own first. */
  families: LoopFamily[];
  queue: LoopQueue;
}

export interface FeedForward {
  week_start: string;
  grade: number;
  known: { mastered: number; developing: number; rated: number };
  skills: {
    standard_id: string;
    subject: string;
    grade: number;
    description: string;
    reason: string;
  }[];
}

const KEY = ['loop-overview'];

export function useLoopOverview() {
  return useQuery({
    queryKey: KEY,
    queryFn: async () => (await apiClient.get<LoopOverview>('/loop-admin/overview')).data,
    refetchInterval: 3000,
  });
}

export function errorMessage(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (detail && typeof detail === 'object' && 'message' in detail)
    return String((detail as { message: unknown }).message);
  return 'That did not work. Try again.';
}

/** A loop-admin call; the overview refreshes once it settles, whether it worked or not. */
function useLoopMutation<V = void>(mutationFn: (v: V) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSettled: () => qc.invalidateQueries({ queryKey: KEY }) });
}

const post = async (url: string, body?: object) => (await apiClient.post(url, body)).data;

export const useLoopAction = (studentId: string) =>
  useLoopMutation((v: { action: string; option?: string; week?: string; plan_id?: string }) =>
    post(`/loop-admin/students/${studentId}/actions/${v.action}`, {
      option: v.option,
      week: v.week || undefined,
      plan_id: v.plan_id,
    })
  );

export const useSeedDemo = () => useLoopMutation(() => post('/loop-admin/seed-demo'));

export const useRetryJob = () =>
  useLoopMutation((jobId: number) => post(`/loop-admin/jobs/${jobId}/retry`));

export function useFeedForward(studentId: string, enabled: boolean) {
  return useQuery({
    queryKey: ['loop-feed-forward', studentId],
    enabled,
    queryFn: async () =>
      (await apiClient.get<FeedForward>(`/loop-admin/students/${studentId}/feed-forward`)).data,
  });
}

export function useWeekReview(studentId: string, planId: string | null) {
  return useQuery({
    queryKey: ['loop-week-review', studentId, planId],
    enabled: !!planId,
    queryFn: async () =>
      (await apiClient.get<WeekReview>(`/loop-admin/students/${studentId}/weeks/${planId}/review`))
        .data,
  });
}
