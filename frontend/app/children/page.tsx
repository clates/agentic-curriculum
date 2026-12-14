import type { Metadata } from 'next';
import { ParentShell } from '@/components/parent/ParentShell';
import { ChildrenList } from '@/components/parent/ChildrenList';
import { copy } from '@/lib/copy';

export const metadata: Metadata = { title: copy.children.title };

export default function ChildrenPage() {
  return (
    <ParentShell>
      <ChildrenList />
    </ParentShell>
  );
}
