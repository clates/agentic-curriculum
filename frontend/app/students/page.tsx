'use client';

import { useState, useEffect } from 'react';
import Link from 'next/link';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Button, Input, Modal } from '@/components/ui';
import { Navigation } from '@/components/Navigation';
import { studentsApi, parseMetadata } from '@/lib/api';
import { useStudents } from '@/lib/hooks';
import { useMe } from '@/lib/useMe';
import { copy } from '@/lib/copy';
import { primaryButton } from '@/components/parent/states';

// "dinosaurs, baking" -> ['dinosaurs', 'baking'] (the weekly topics are built from these)
function parseInterests(raw: string | undefined): string[] {
  return (raw ?? '')
    .split(/[,;\n]/)
    .map((x) => x.trim())
    .filter(Boolean)
    .slice(0, 8);
}

const studentSchema = z.object({
  name: z.string().trim().min(1, 'Add a first name').max(80, 'Keep the name under 80 characters'),
  birthday: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, 'Pick a birthday'),
  avatar_url: z
    .string()
    .url('Use a full link to a picture')
    .startsWith('https://', 'Use a link that starts with https://')
    .optional()
    .or(z.literal('')),
  notes: z.string().max(2000, 'Keep notes under 2,000 characters').optional(),
  interests: z.string().optional(),
});

type StudentFormData = z.infer<typeof studentSchema>;

const toMetadata = (data: StudentFormData) => ({
  name: data.name,
  birthday: data.birthday,
  avatar_url: data.avatar_url || undefined,
  notes: data.notes || undefined,
  interests: parseInterests(data.interests),
});

export default function StudentsPage() {
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingStudent, setEditingStudent] = useState<string | null>(null);
  const [deletingStudent, setDeletingStudent] = useState<string | null>(null);

  const { data: students, isLoading: studentsLoading } = useStudents();
  const me = useMe();
  const isLoading = studentsLoading || me.isLoading;
  const queryClient = useQueryClient();

  const {
    register,
    handleSubmit,
    reset,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<StudentFormData>({
    resolver: zodResolver(studentSchema),
  });

  // Update form when editing
  useEffect(() => {
    if (editingStudent && students) {
      const student = students.find((s) => s.student_id === editingStudent);
      if (student) {
        const metadata = parseMetadata(student.metadata_blob);
        if (metadata) {
          setValue('name', metadata.name);
          setValue('birthday', metadata.birthday);
          setValue('avatar_url', metadata.avatar_url || '');
          setValue('notes', metadata.notes || '');
          setValue('interests', (metadata.interests ?? []).join(', '));
        }
        setIsModalOpen(true);
      }
    }
  }, [editingStudent, students, setValue]);

  const handleCloseModal = () => {
    setIsModalOpen(false);
    setEditingStudent(null);
    reset();
  };

  const onSaved = () => {
    queryClient.invalidateQueries({ queryKey: ['students'] });
    handleCloseModal();
  };

  const createMutation = useMutation({
    mutationFn: (data: StudentFormData) =>
      studentsApi.createStudent({ metadata: toMetadata(data) }), // the server picks the id
    onSuccess: onSaved,
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: StudentFormData }) =>
      studentsApi.updateStudent(id, { metadata: toMetadata(data) }),
    onSuccess: onSaved,
  });

  const deleteMutation = useMutation({
    mutationFn: (studentId: string) => studentsApi.deleteStudent(studentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['students'] });
      setDeletingStudent(null);
    },
  });

  const onSubmit = (data: StudentFormData) =>
    editingStudent
      ? updateMutation.mutate({ id: editingStudent, data })
      : createMutation.mutate(data);

  const handleAddNew = () => {
    setEditingStudent(null);
    reset();
    setIsModalOpen(true);
  };

  if (isLoading) {
    return (
      <div className="bg-background min-h-screen">
        {/* Navigation Bar */}
        <Navigation />

        <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
          <div className="animate-pulse">
            <div className="mb-6 h-8 w-48 rounded bg-neutral-200"></div>
            <div className="space-y-4">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-24 rounded bg-neutral-200"></div>
              ))}
            </div>
          </div>
        </div>
      </div>
    );
  }

  const isEditing = !!editingStudent;
  const activeMutation = isEditing ? updateMutation : createMutation;
  // Login on: a new child goes through the parent form (two grades, first week), not this one.
  const addButton = me.data?.auth_required ? (
    <Link href="/children/new?from=students" className={primaryButton}>
      {copy.childForm.addButton}
    </Link>
  ) : (
    <Button onClick={handleAddNew}>Add Student</Button>
  );

  return (
    <div className="bg-background min-h-screen">
      {/* Navigation Bar */}
      <Navigation />

      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        {/* Header */}
        <div className="mb-8 flex items-center justify-between">
          <h1 className="text-foreground text-3xl font-semibold">Manage Students</h1>
          {addButton}
        </div>

        {/* Students List */}
        {!students || students.length === 0 ? (
          <div className="rounded-lg bg-white p-12 text-center shadow-sm">
            <svg
              className="mx-auto mb-4 h-16 w-16 text-neutral-300"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"
              />
            </svg>
            <h3 className="text-foreground mb-2 text-lg font-medium">No Students Yet</h3>
            <p className="mb-4 text-neutral-600">Get started by adding your first student</p>
            {addButton}
          </div>
        ) : (
          <div className="space-y-4">
            {students.map((student) => {
              const metadata = parseMetadata(student.metadata_blob);
              return (
                <div
                  key={student.student_id}
                  className="flex flex-col gap-4 rounded-lg bg-white p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between sm:p-6"
                >
                  <div className="flex min-w-0 items-center space-x-4">
                    {metadata?.avatar_url ? (
                      <img
                        src={metadata.avatar_url}
                        alt={metadata.name}
                        className="h-16 w-16 rounded-full"
                      />
                    ) : (
                      <div className="bg-primary-200 h-16 w-16 rounded-full"></div>
                    )}
                    <div>
                      <h3 className="text-foreground text-lg font-semibold">
                        {metadata?.name || 'Unknown'}
                      </h3>
                      <p className="text-sm text-neutral-600">ID: {student.student_id}</p>
                      <p className="text-sm text-neutral-500">
                        Birthday: {metadata?.birthday || 'Not set'}
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setEditingStudent(student.student_id)}
                    >
                      Edit
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-danger-600 border-danger-600 hover:bg-danger-50"
                      onClick={() => setDeletingStudent(student.student_id)}
                    >
                      Delete
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Create/Edit Student Modal */}
        <Modal
          isOpen={isModalOpen}
          onClose={handleCloseModal}
          title={isEditing ? 'Edit Student' : 'Add New Student'}
        >
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            {editingStudent && (
              <Input
                id="field-student_id"
                label="Student ID"
                value={editingStudent}
                readOnly
                disabled
                className="cursor-not-allowed bg-neutral-100"
              />
            )}

            <Input label="Full Name" {...register('name')} error={errors.name?.message} />

            <Input
              label="Birthday"
              type="date"
              {...register('birthday')}
              error={errors.birthday?.message}
              helperText="Format: YYYY-MM-DD"
            />

            <Input
              label="Avatar URL (optional)"
              {...register('avatar_url')}
              error={errors.avatar_url?.message}
            />

            <Input
              label="Interests (optional)"
              {...register('interests')}
              helperText="What they love, separated by commas (e.g., dinosaurs, baking, soccer). We build weekly topics from these."
            />

            <div>
              <label className="mb-2 block text-sm font-medium text-neutral-700">
                Notes (optional)
              </label>
              <textarea
                {...register('notes')}
                className="text-foreground focus:border-primary-500 focus:ring-primary-100 w-full rounded-sm border-2 border-neutral-300 bg-white px-4 py-3 text-base focus:ring-3 focus:outline-none"
                rows={3}
                placeholder="Any special notes about this student..."
              />
            </div>

            {activeMutation.error && (
              <div className="bg-danger-50 border-danger-200 text-danger-700 rounded border p-3 text-sm">
                {activeMutation.error instanceof Error
                  ? activeMutation.error.message
                  : `Failed to ${isEditing ? 'update' : 'create'} student`}
              </div>
            )}

            <div className="flex justify-end space-x-3 pt-4">
              <Button type="button" variant="ghost" onClick={handleCloseModal}>
                Cancel
              </Button>
              <Button type="submit" disabled={isSubmitting || activeMutation.isPending}>
                {activeMutation.isPending
                  ? isEditing
                    ? 'Updating...'
                    : 'Creating...'
                  : isEditing
                    ? 'Update Student'
                    : 'Create Student'}
              </Button>
            </div>
          </form>
        </Modal>

        {/* Delete Confirmation Modal */}
        {deletingStudent && (
          <Modal isOpen={true} onClose={() => setDeletingStudent(null)} title="Delete Student">
            <div>
              <p className="mb-6 text-neutral-700">
                Are you sure you want to delete this student? This action cannot be undone and will
                remove all associated lesson plans and worksheets.
              </p>
              {deleteMutation.error && (
                <div className="bg-danger-50 border-danger-200 text-danger-700 mb-4 rounded border p-3 text-sm">
                  {deleteMutation.error instanceof Error
                    ? deleteMutation.error.message
                    : 'Failed to delete student'}
                </div>
              )}
              <div className="flex justify-end space-x-3">
                <Button variant="ghost" onClick={() => setDeletingStudent(null)}>
                  Cancel
                </Button>
                <Button
                  variant="primary"
                  className="bg-danger-600 hover:bg-danger-700"
                  onClick={() => deleteMutation.mutate(deletingStudent)}
                  disabled={deleteMutation.isPending}
                >
                  {deleteMutation.isPending ? 'Deleting...' : 'Delete Student'}
                </Button>
              </div>
            </div>
          </Modal>
        )}
      </div>
    </div>
  );
}
