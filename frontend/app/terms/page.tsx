import type { Metadata } from 'next';
import { NotYet } from '@/components/landing/NotYet';
import { copy } from '@/lib/copy';

export const metadata: Metadata = { title: copy.notYet.termsTitle };

export default function TermsPage() {
  return <NotYet title={copy.notYet.termsTitle} notice={copy.notYet.terms} />;
}
