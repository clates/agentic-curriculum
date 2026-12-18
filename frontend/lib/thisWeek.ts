import { useQuery } from '@tanstack/react-query';
import { apiClient } from '@/lib/api';
import { PARENT_QUERY } from '@/lib/parentQuery';

export type NextAction = 'check_in' | 'writing' | 'pick' | 'print' | 'done';

export interface ChildCard {
  student_id: string;
  first_name: string;
  plan_id: string;
  week_start: string;
  next_action: NextAction;
  options_expired: boolean;
  needs_attention: boolean;
  pick_deadline: string | null;
  print_deadline: string | null;
  packet_id: string | null;
  feedback_packet_id: string | null;
}

const THIS_WEEK = {
  queryKey: ['this-week'],
  queryFn: async (): Promise<ChildCard[]> => {
    const { data } = await apiClient.get('/this-week');
    return data.children;
  },
  ...PARENT_QUERY,
};

export function useThisWeek() {
  return useQuery(THIS_WEEK);
}

/** Writing ideas or a week takes minutes, so a check every ten seconds is soon enough. */
export const WRITING_CHECK_MS = 10_000;

/**
 * This week for a screen that waits on the server: checked again while a child's ideas or week are
 * being written (only `studentId`'s, if given), and not once none are. A hidden tab doesn't check
 * (the library's default). A check that fails leaves the cards up, since the next one may work.
 */
export function useThisWeekWhileWriting(studentId?: string) {
  const writing = (cards: ChildCard[] | undefined) =>
    !!cards?.some((c) => c.next_action === 'writing' && (!studentId || c.student_id === studentId));
  const { data, error, isLoading, refetch } = useQuery({
    ...THIS_WEEK,
    refetchInterval: (query) => (writing(query.state.data) ? WRITING_CHECK_MS : false),
  });
  return { data, error: writing(data) ? null : error, isLoading, refetch };
}
