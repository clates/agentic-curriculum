import { Suspense } from 'react';
import { LoginForm } from '@/components/parent/LoginForm';
import { signupMode } from '@/lib/auth';

// The sign-up mode is read per request, so changing SIGNUP_MODE needs no rebuild.
export const dynamic = 'force-dynamic';

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm inviteRequired={signupMode() === 'invite'} />
    </Suspense>
  );
}
