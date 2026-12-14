import type { Metadata } from 'next';
import { Suspense } from 'react';
import { LoginForm } from '@/components/parent/LoginForm';
import { copy } from '@/lib/copy';

export const metadata: Metadata = { title: copy.signUp.title };

/** Creating an account, as its own address: the front page and the invite email link here. */
export default function SignUpPage() {
  return (
    <Suspense>
      <LoginForm startAt="create" />
    </Suspense>
  );
}
