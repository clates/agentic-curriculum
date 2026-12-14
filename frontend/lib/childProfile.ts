import { useQuery } from '@tanstack/react-query';
import { studentsApi, type StudentProfile } from '@/lib/api';
import { PARENT_QUERY } from '@/lib/parentQuery';
import type { ChildFields } from '@/components/parent/ChildForm';

/** A child as the parent screens show it: the stored fields, with safe defaults for older rows. */
export interface ChildRow extends ChildFields {
  student_id: string;
  firstName: string;
  hasGrades: boolean;
}

export function toChildRow(profile: StudentProfile): ChildRow {
  let meta: Record<string, unknown> = {};
  try {
    meta = profile.metadata_blob ? JSON.parse(profile.metadata_blob) : {};
  } catch {
    meta = {};
  }
  const name = typeof meta.name === 'string' ? meta.name : '';
  const grade = (v: unknown) => (typeof v === 'number' && v >= 0 && v <= 8 ? v : null);
  const math = grade(meta.math_grade);
  const la = grade(meta.la_grade);
  return {
    student_id: profile.student_id,
    name,
    firstName: name.trim().split(/\s+/)[0] ?? '',
    interests: Array.isArray(meta.interests)
      ? meta.interests.filter((x): x is string => typeof x === 'string')
      : [],
    math_grade: math ?? 0,
    la_grade: la ?? 0,
    notes: typeof meta.notes === 'string' ? meta.notes : '',
    hasGrades: math != null && la != null,
  };
}

/** The family's children, in the order the server lists them. */
export function useChildren() {
  return useQuery({
    queryKey: ['students'],
    queryFn: studentsApi.listStudents,
    select: (rows: StudentProfile[]) => rows.map(toChildRow),
    ...PARENT_QUERY,
  });
}

/** One child, for the edit screen. A missing or someone else's child answers 404. */
export function useChild(studentId: string) {
  return useQuery({
    queryKey: ['child', studentId],
    queryFn: async () => toChildRow(await studentsApi.getStudent(studentId)),
    ...PARENT_QUERY,
  });
}
