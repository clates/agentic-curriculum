import { useQuery } from '@tanstack/react-query';
import { parseMetadata, studentsApi, type StudentMetadata, type StudentProfile } from '@/lib/api';
import { PARENT_QUERY } from '@/lib/parentQuery';

/** What the child form edits, as the server stores it. A grade is null on an older row without one. */
export interface ChildFields {
  name: string;
  interests: string[];
  math_grade: number | null;
  la_grade: number | null;
  notes: string;
}

export interface ChildRow extends ChildFields {
  student_id: string;
  firstName: string;
}

export function toChildRow(profile: StudentProfile): ChildRow {
  const meta: Partial<StudentMetadata> = parseMetadata(profile.metadata_blob) ?? {};
  const grade = (v: unknown) => (typeof v === 'number' && v >= 0 && v <= 8 ? v : null);
  const name = meta.name ?? '';
  return {
    student_id: profile.student_id,
    name,
    firstName: name.trim().split(/\s+/)[0],
    interests: meta.interests ?? [],
    math_grade: grade(meta.math_grade),
    la_grade: grade(meta.la_grade),
    notes: meta.notes ?? '',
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

/** One child. A missing or someone else's child answers 404. */
export const childQuery = (studentId: string) => ({
  queryKey: ['child', studentId],
  queryFn: async () => toChildRow(await studentsApi.getStudent(studentId)),
  ...PARENT_QUERY,
});

export const useChild = (studentId: string) => useQuery(childQuery(studentId));
