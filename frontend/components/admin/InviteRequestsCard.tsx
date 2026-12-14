'use client';

import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { apiClient } from '@/lib/api';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { copy } from '@/lib/copy';

interface InviteRequest {
  id: string;
  email: string;
  grades: string[];
  requested_at: string;
  times_asked: number;
  invited_at: string | null;
}

interface InviteRequests {
  mode: 'invite' | 'open';
  requests: InviteRequest[];
}

const KEY = ['admin', 'invite-requests'];
const day = (iso: string) => new Date(iso).toLocaleDateString();

/** Families who asked for an invite on the front page. "Send an invite" emails them a code. */
export function InviteRequestsCard() {
  const client = useQueryClient();
  const [notice, setNotice] = useState('');
  const list = useQuery({
    queryKey: KEY,
    queryFn: async () => (await apiClient.get<InviteRequests>('/admin-api/invite-requests')).data,
  });
  const send = useMutation({
    mutationFn: async (id: string) =>
      (await apiClient.post<{ email: string }>(`/admin-api/invite-requests/${id}/invite`)).data,
    onMutate: () => setNotice(''),
    onSuccess: (data) => setNotice(copy.admin.requestSent(data.email)),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  });
  const remove = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/admin-api/invite-requests/${id}`),
    onMutate: () => setNotice(''),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  });
  const busy = send.isPending || remove.isPending;
  const requests = list.data?.requests ?? [];
  const waiting = requests.filter((r) => !r.invited_at).length;
  const hasAccount = isAxiosError(send.error) && send.error.response?.status === 409;

  return (
    <Card className="mt-6">
      <h2 className="text-xl font-semibold text-neutral-900">{copy.admin.requestsTitle}</h2>
      {list.data ? (
        <p className="mt-2 text-lg font-semibold text-neutral-900">
          {copy.admin.requestsWaiting(waiting)}
        </p>
      ) : null}
      <p className="mt-2 text-neutral-700">
        {list.data?.mode === 'open' ? copy.admin.requestsOpen : copy.admin.requestsBody}
      </p>
      <div role="status" className="mt-3 min-h-6 text-neutral-900">
        {notice}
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
                <p className="text-sm text-neutral-700">
                  {r.grades.length
                    ? copy.admin.requestGrades(r.grades.join(', '))
                    : copy.admin.requestNoGrades}
                </p>
                <p className="text-sm text-neutral-700">
                  {r.invited_at
                    ? copy.admin.requestInvited(day(r.invited_at))
                    : copy.admin.requestAsked(day(r.requested_at), r.times_asked)}
                </p>
              </div>
              <div className="flex gap-2">
                <Button
                  className="min-h-11"
                  variant={r.invited_at ? 'secondary' : 'primary'}
                  disabled={busy}
                  onClick={() => send.mutate(r.id)}
                >
                  {send.isPending && send.variables === r.id
                    ? copy.admin.requestSending
                    : r.invited_at
                      ? copy.admin.requestSendAgain
                      : copy.admin.requestSend}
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
