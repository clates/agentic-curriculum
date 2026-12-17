import type { Metadata } from 'next';
import { NotYet } from '@/components/landing/NotYet';
import { copy } from '@/lib/copy';

export const metadata: Metadata = { title: copy.notYet.privacyTitle };

export default function PrivacyPage() {
  return <NotYet title={copy.notYet.privacyTitle} notice={copy.notYet.privacy} />;
}
