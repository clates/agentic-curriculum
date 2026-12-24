'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { apiClient } from '@/lib/api';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { copy } from '@/lib/copy';

type Problem = keyof typeof copy.admin.mailProblem;

interface InviteRequest {
  id: string;
  email: string;
  grades: string[];
  reason: string;
  requested_at: string;
  times_asked: number;
  invited_at: string | null;
  /** Where the latest invite's email is. "sent" means the mail server accepted it. */
  mail: 'none' | 'sending' | 'retrying' | 'sent' | 'failed' | 'unknown';
  problem: Problem | null;
}

interface InviteRequests {
  requests: InviteRequest[];
  notices: { missing: string[]; unsent: number };
  mail_missing: string[];
}

interface TestEmail {
  accepted: boolean;
  problem: Problem | null;
  to: string[];
}

const KEY = ['admin', 'invite-requests'];
const day = (iso: string) => new Date(iso).toLocaleDateString();
const why = (problem: Problem | null) => copy.admin.mailProblem[problem ?? 'other'];
const status = (error: unknown) => (isAxiosError(error) ? error.response?.status : undefined);

/** Look again soon while an email is on its way, and now and then while one waits to be retried. */
function lookAgainMs(requests: InviteRequest[] = []): number | false {
  if (requests.some((r) => r.mail === 'sending')) return 1500;
  return requests.some((r) => r.mail === 'retrying') ? 15_000 : false;
}

/** Why the latest invite isn't out. Its button says when one is being sent. */
function mailLine(r: InviteRequest): string | null {
  if (r.mail === 'retrying') return copy.admin.requestRetrying(why(r.problem));
  if (r.mail === 'failed') return copy.admin.requestNotSent(why(r.problem));
  return null;
}

function sendLabel(r: InviteRequest): string {
  if (r.mail === 'sending') return copy.admin.requestSending;
  if (r.mail === 'retrying') return copy.admin.requestTryNow;
  if (r.mail === 'failed') return copy.admin.requestTryAgain;
  return r.invited_at ? copy.admin.requestSendAgain : copy.admin.requestSend;
}

/** What became of the invite just asked for; read out as it changes. */
function sendResult(r: InviteRequest): string {
  if (r.mail === 'sent') return copy.admin.requestSent(r.email);
  if (r.mail === 'retrying' || r.mail === 'failed') return copy.admin.requestNotSentTo(r.email);
  return copy.admin.requestSendingTo(r.email);
}

/** Whether the owner hears of new requests: what to set when not, a test email when so. */
function Notices({ missing, unsent }: InviteRequests['notices']) {
  const test = useMutation({
    mutationFn: async () => (await apiClient.post<TestEmail>('/admin-api/test-email')).data,
  });
  if (missing.length) {
    return (
      <p className="mt-3 font-medium text-neutral-900">
        {copy.admin.noticesOff(missing.join(' and '))}
      </p>
    );
  }
  return (
    <div className="mt-3">
      {unsent ? (
        <p className="mb-3 font-medium text-neutral-900">{copy.admin.noticesUnsent(unsent)}</p>
      ) : null}
      <Button
        className="min-h-11"
        variant="secondary"
        disabled={test.isPending}
        onClick={() => test.mutate()}
      >
        {test.isPending ? copy.admin.requestSending : copy.admin.testEmail}
      </Button>
      <div role="status" className="mt-2 text-neutral-900">
        {test.data
          ? test.data.accepted
            ? copy.admin.testEmailAccepted(test.data.to.join(', '))
            : copy.admin.testEmailRefused(why(test.data.problem))
          : null}
      </div>
      {test.isError ? (
        <p role="alert" className="mt-2 text-neutral-700">
          {status(test.error) === 429 ? copy.admin.testEmailLimit : copy.admin.requestActionFailed}
        </p>
      ) : null}
    </div>
  );
}

/** Families who asked for an invite on the front page. "Send an invite" emails them a code. */
export function InviteRequestsCard() {
  const client = useQueryClient();
  const list = useQuery({
    queryKey: KEY,
    queryFn: async () => (await apiClient.get<InviteRequests>('/admin-api/invite-requests')).data,
    refetchInterval: (query) => lookAgainMs(query.state.data?.requests),
  });
  const send = useMutation({
    mutationFn: async (id: string) =>
      (await apiClient.post<{ email: string }>(`/admin-api/invite-requests/${id}/invite`)).data,
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  });
  const remove = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/admin-api/invite-requests/${id}`),
    onMutate: () => send.reset(),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  });
  const busy = send.isPending || remove.isPending;
  const requests = list.data?.requests ?? [];
  const waiting = requests.filter((r) => !r.invited_at).length;
  const hasAccount = status(send.error) === 409;
  const asked = send.isSuccess ? requests.find((r) => r.id === send.variables) : undefined;

  return (
    <Card className="mt-6">
      <h2 className="text-xl font-semibold text-neutral-900">{copy.admin.requestsTitle}</h2>
      {list.data ? (
        <p className="mt-2 text-lg font-semibold text-neutral-900">
          {copy.admin.requestsWaiting(waiting)}
        </p>
      ) : null}
      <p className="mt-2 text-neutral-700">{copy.admin.requestsBody}</p>
      {list.data ? <Notices {...list.data.notices} /> : null}
      {list.data?.mail_missing.length ? (
        <p className="mt-3 font-medium text-neutral-900">
          {copy.admin.invitesOff(list.data.mail_missing.join(' and '))}
        </p>
      ) : null}
      <div role="status" className="mt-3 min-h-6 text-neutral-900">
        {asked ? sendResult(asked) : null}
      </div>
      {send.isError || remove.isError ? (
        <p role="alert" className="text-neutral-700">
          {hasAccount ? copy.admin.requestHasAccount : copy.admin.requestActionFailed}
        </p>
      ) : null}
      {list.isError ? (
        <p role="alert" className="mt-3 text-neutral-700">
          {copy.admin.requestsFailed}
        </p>
      ) : (
        <ul className="mt-2 divide-y divide-neutral-200" data-testid="invite-requests">
          {requests.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="font-medium break-all text-neutral-900">{r.email}</p>
                {r.reason ? (
                  <p className="text-neutral-900 wrap-anywhere">
                    {copy.admin.requestReason(r.reason)}
                  </p>
                ) : null}
                <p className="text-sm text-neutral-700">
                  {r.grades.length
                    ? copy.admin.requestGrades(r.grades.join(', '))
                    : copy.admin.requestNoGrades}
                </p>
                <p className="text-sm text-neutral-700">
                  {r.invited_at && r.mail === 'sent'
                    ? copy.admin.requestInvited(day(r.invited_at))
                    : r.invited_at && r.mail === 'unknown'
                      ? copy.admin.requestUnknown(day(r.invited_at))
                      : copy.admin.requestAsked(day(r.requested_at), r.times_asked)}
                </p>
                {mailLine(r) ? <p className="font-medium text-neutral-900">{mailLine(r)}</p> : null}
              </div>
              <div className="flex gap-2">
                <Button
                  className="min-h-11"
                  variant={r.invited_at ? 'secondary' : 'primary'}
                  disabled={busy || r.mail === 'sending'}
                  onClick={() => send.mutate(r.id)}
                >
                  {send.isPending && send.variables === r.id
                    ? copy.admin.requestSending
                    : sendLabel(r)}
                </Button>
                <Button
                  className="min-h-11"
                  variant="ghost"
                  disabled={busy}
                  aria-label={copy.admin.requestRemoveLabel(r.email)}
                  onClick={() => remove.mutate(r.id)}
                >
                  {copy.admin.requestRemove}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
