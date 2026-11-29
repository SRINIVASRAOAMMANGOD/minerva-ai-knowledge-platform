import { ChangeEvent, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, FileText, MessageSquarePlus, RefreshCw, Search, Trash2, Upload } from 'lucide-react';
import { chatApi } from '../api/chat';
import { extractErrorMessage } from '../api/client';
import { documentsApi } from '../api/documents';
import { useAuth } from '../contexts/AuthContext';
import { DOCUMENT_CATEGORIES } from '../utils/documentCategories';
import { formatBytes, validateClientFile } from '../utils/fileValidation';

export function DocumentsPage() {
  const { isGuest } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [uploadCategory, setUploadCategory] = useState('general');
  const [uploadCategoryDesc, setUploadCategoryDesc] = useState('');
  const [uploadStage, setUploadStage] = useState<string | null>(null);
  const [failedFile, setFailedFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ['documents', search, statusFilter],
    queryFn: () =>
      documentsApi.listLibrary({
        search: search.trim() || undefined,
        status: statusFilter || undefined,
        limit: 50,
        offset: 0,
      }),
    staleTime: 0,
    refetchOnMount: 'always',
  });

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const uploadId =
        typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;
      setFailedFile(null);
      setUploadStage(`Uploading document: ${file.name}...`);
      const poller = window.setInterval(() => {
        void documentsApi
          .getUploadStatus(uploadId)
          .then((st) => {
            if (st?.label) setUploadStage(`${st.label}: ${file.name}`);
          })
          .catch(() => {});
      }, 400);
      try {
        return await documentsApi.upload(
          file,
          undefined,
          uploadCategory,
          uploadCategory === 'others' ? uploadCategoryDesc.trim() : undefined,
          uploadId,
        );
      } finally {
        window.clearInterval(poller);
      }
    },
    onSuccess: (res) => {
      setUploadStage(`Completed: "${res.filename}" (${res.chunks} chunks indexed).`);
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    },
    onError: (err, file) => {
      setUploadStage(null);
      setFailedFile(file);
      setError(extractErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => documentsApi.delete(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const retryMutation = useMutation({
    mutationFn: (id: number) => documentsApi.retry(id),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const categoryMutation = useMutation({
    mutationFn: ({
      id,
      category,
      categoryDescription,
    }: {
      id: number;
      category: string;
      categoryDescription?: string | null;
    }) => documentsApi.updateCategory(id, category, categoryDescription),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['conv-docs'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    e.target.value = '';
    if (files.length === 0) return;

    if (uploadCategory === 'others' && !uploadCategoryDesc.trim()) {
      setError('Please describe the document and its intended purpose when selecting Others.');
      return;
    }
    setError(null);
    for (const file of files) {
      const validationError = validateClientFile(file);
      if (validationError) {
        setError(validationError);
        continue;
      }
      await uploadMutation.mutateAsync(file).catch(() => {});
    }
  };

  const handleAttachToNewChat = async (docId: number, filename: string) => {
    try {
      const conv = await chatApi.createConversation(filename);
      await chatApi.attachDocument(conv.id, docId);
      void queryClient.invalidateQueries({ queryKey: ['conversations'] });
      navigate(`/chat/${conv.id}`);
    } catch (err) {
      setError(extractErrorMessage(err));
    }
  };

  const docs = data?.items || [];

  return (
    <div className="h-full overflow-y-auto bg-zinc-50 p-6 dark:bg-zinc-950 lg:p-8">
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 dark:text-white">Document Library</h1>
            <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
              {isGuest
                ? 'Guest uploads are temporary and cleaned up when your session expires.'
                : 'Upload PDF, TXT, or Markdown files for persistent Qdrant indexing.'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Library upload category"
              value={uploadCategory}
              onChange={(e) => setUploadCategory(e.target.value)}
              className="rounded-xl border border-zinc-200 bg-white px-3 py-2 text-xs text-zinc-800 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-900 dark:text-zinc-200"
            >
              {DOCUMENT_CATEGORIES.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-medium text-white shadow-sm transition hover:bg-indigo-500">
              <Upload className="h-3.5 w-3.5" />
              <span>{uploadMutation.isPending ? 'Uploading...' : 'Upload Document'}</span>
              <input
                type="file"
                multiple
                accept=".pdf,.txt,.md"
                onChange={(e) => void handleFileChange(e)}
                disabled={uploadMutation.isPending}
                className="hidden"
              />
            </label>
          </div>
        </div>

        {uploadCategory === 'others' && (
          <div className="rounded-2xl border border-zinc-200 bg-white p-3.5 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/70">
            <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
              Describe the document and its intended purpose
            </label>
            <input
              type="text"
              value={uploadCategoryDesc}
              onChange={(e) => setUploadCategoryDesc(e.target.value)}
              placeholder="e.g., Personal medical lab report for extracting key values..."
              aria-label="Library custom document purpose"
              className="w-full rounded-xl border border-zinc-200 bg-zinc-50 px-3 py-2 text-xs text-zinc-900 placeholder-zinc-400 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-950 dark:text-zinc-100 dark:placeholder-zinc-500"
            />
          </div>
        )}

        {uploadStage && (
          <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs text-indigo-700 dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-200">
            {uploadStage}
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="flex items-center justify-between gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
          >
            <span>{error}</span>
            {failedFile && (
              <button
                type="button"
                onClick={() => uploadMutation.mutate(failedFile)}
                className="shrink-0 rounded-lg border border-rose-300 bg-rose-100 px-2.5 py-1 text-[11px] font-medium text-rose-800 hover:bg-rose-200 dark:border-rose-400/40 dark:bg-rose-500/20 dark:text-rose-100 dark:hover:bg-rose-500/30"
              >
                Retry upload
              </button>
            )}
          </div>
        )}

        {/* Filters */}
        <div className="flex flex-wrap gap-3">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-zinc-400 dark:text-zinc-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search documents by filename..."
              aria-label="Search documents"
              className="w-full rounded-xl border border-zinc-200 bg-white py-2 pl-9 pr-3 text-xs text-zinc-900 placeholder-zinc-400 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-900/70 dark:text-zinc-100 dark:placeholder-zinc-500"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by status"
            className="rounded-xl border border-zinc-200 bg-white px-3 py-2 text-xs text-zinc-800 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-900/70 dark:text-zinc-200"
          >
            <option value="">All statuses</option>
            <option value="processed">Processed</option>
            <option value="indexed">Indexed</option>
            <option value="failed">Failed</option>
          </select>
        </div>

        {/* Document List */}
        {isLoading ? (
          <div className="py-12 text-center text-sm text-zinc-500 dark:text-zinc-400">Loading documents...</div>
        ) : docs.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-zinc-300 bg-white py-14 text-center dark:border-white/[0.1] dark:bg-zinc-900/30">
            <FileText className="mx-auto mb-3 h-8 w-8 text-zinc-400 dark:text-zinc-600" />
            <p className="text-sm text-zinc-500 dark:text-zinc-400">No documents found.</p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-zinc-200 bg-white shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/60">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-zinc-200 text-[11px] uppercase tracking-wider text-zinc-500 dark:border-white/[0.06]">
                <tr>
                  <th className="px-4 py-3">Filename</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Size</th>
                  <th className="px-4 py-3">Chunks</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Uploaded</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 dark:divide-white/[0.06]">
                {docs.map((doc) => (
                  <tr key={doc.id} className="transition hover:bg-zinc-50 dark:hover:bg-zinc-800/30">
                    <td className="px-4 py-3 font-medium text-zinc-900 dark:text-zinc-100">
                      <div>{doc.filename}</div>
                      {doc.error_message && (
                        <div className="text-xs text-rose-600 dark:text-rose-400">{doc.error_message}</div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <select
                        aria-label={`Category for ${doc.filename}`}
                        value={doc.category || 'general'}
                        onChange={(e) => {
                          const nextCat = e.target.value;
                          if (nextCat === 'others') {
                            const desc = window.prompt(
                              'Describe the document and its intended purpose:',
                              doc.category_description || '',
                            );
                            if (!desc || !desc.trim()) return;
                            categoryMutation.mutate({
                              id: doc.id,
                              category: nextCat,
                              categoryDescription: desc.trim(),
                            });
                          } else {
                            categoryMutation.mutate({
                              id: doc.id,
                              category: nextCat,
                              categoryDescription: null,
                            });
                          }
                        }}
                        className="rounded-lg border border-zinc-200 bg-zinc-50 px-2 py-1 text-xs text-zinc-800 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-950 dark:text-zinc-200"
                      >
                        {DOCUMENT_CATEGORIES.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.label}
                          </option>
                        ))}
                      </select>
                      {doc.category === 'others' && doc.category_description && (
                        <div className="mt-1 max-w-[180px] truncate text-[11px] text-zinc-500 dark:text-zinc-400">
                          {doc.category_description}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs uppercase text-zinc-500 dark:text-zinc-400">{doc.file_type}</td>
                    <td className="px-4 py-3 text-xs text-zinc-500 dark:text-zinc-400">
                      {formatBytes(doc.file_size)}
                    </td>
                    <td className="px-4 py-3 text-xs text-zinc-700 dark:text-zinc-300">{doc.chunk_count}</td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                          doc.status === 'failed'
                            ? 'bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300'
                            : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300'
                        }`}
                      >
                        {doc.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-zinc-500 dark:text-zinc-400">
                      {new Date(doc.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        {doc.status !== 'failed' && (
                          <button
                            type="button"
                            title="Use in new chat"
                            aria-label={`Attach ${doc.filename} to chat`}
                            onClick={() => void handleAttachToNewChat(doc.id, doc.filename)}
                            className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-emerald-600 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-emerald-300"
                          >
                            <MessageSquarePlus className="h-4 w-4" />
                          </button>
                        )}
                        {!isGuest && (
                          <>
                            <button
                              type="button"
                              aria-label={`Download ${doc.filename}`}
                              onClick={() => void documentsApi.download(doc.id, doc.filename)}
                              className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-indigo-600 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-indigo-300"
                            >
                              <Download className="h-4 w-4" />
                            </button>
                            {doc.status === 'failed' && (
                              <button
                                type="button"
                                aria-label={`Retry ${doc.filename}`}
                                onClick={() => retryMutation.mutate(doc.id)}
                                className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-amber-600 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-amber-300"
                              >
                                <RefreshCw className="h-4 w-4" />
                              </button>
                            )}
                          </>
                        )}
                        <button
                          type="button"
                          aria-label={`Delete ${doc.filename}`}
                          onClick={() => deleteMutation.mutate(doc.id)}
                          className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-rose-600 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-rose-400"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
