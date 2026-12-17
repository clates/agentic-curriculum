'use client';

import { use } from 'react';
import { EditChild } from '@/components/parent/EditChild';

export default function EditChildPage({ params }: { params: Promise<{ studentId: string }> }) {
  const { studentId } = use(params);
  return <EditChild studentId={studentId} />;
}
