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

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;

    const validationError = validateClientFile(file);
    if (validationError) {
      setError(validationError);
      return;
    }
    if (uploadCategory === 'others' && !uploadCategoryDesc.trim()) {
      setError('Please describe the document and its intended purpose when selecting Others.');
      return;
    }
    setError(null);
    uploadMutation.mutate(file);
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
    <div className="h-full overflow-y-auto p-6">
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-100">Document Library</h1>
            <p className="text-xs text-slate-400">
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
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            >
              {DOCUMENT_CATEGORIES.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-sky-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-sky-500">
              <Upload className="h-4 w-4" />
              <span>{uploadMutation.isPending ? 'Uploading...' : 'Upload Document'}</span>
              <input
                type="file"
                accept=".pdf,.txt,.md"
                onChange={handleFileChange}
                disabled={uploadMutation.isPending}
                className="hidden"
              />
            </label>
          </div>
        </div>

        {uploadCategory === 'others' && (
          <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Describe the document and its intended purpose
            </label>
            <input
              type="text"
              value={uploadCategoryDesc}
              onChange={(e) => setUploadCategoryDesc(e.target.value)}
              placeholder="e.g., Personal medical lab report for extracting key values..."
              aria-label="Library custom document purpose"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
        )}

        {uploadStage && (
          <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-200">
            {uploadStage}
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300"
          >
            <span>{error}</span>
            {failedFile && (
              <button
                type="button"
                onClick={() => uploadMutation.mutate(failedFile)}
                className="shrink-0 rounded-md border border-rose-400/50 bg-rose-500/20 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-500/30"
              >
                Retry upload
              </button>
            )}
          </div>
        )}

        {/* Filters */}
        <div className="flex flex-wrap gap-3">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search documents by filename..."
              aria-label="Search documents"
              className="w-full rounded-lg border border-slate-800 bg-slate-900 py-2 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by status"
            className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All statuses</option>
            <option value="processed">Processed</option>
            <option value="indexed">Indexed</option>
            <option value="failed">Failed</option>
          </select>
        </div>

        {/* Document List */}
        {isLoading ? (
          <div className="py-12 text-center text-sm text-slate-400">Loading documents...</div>
        ) : docs.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-800 py-14 text-center">
            <FileText className="mx-auto mb-3 h-8 w-8 text-slate-600" />
            <p className="text-sm text-slate-400">No documents found.</p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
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
              <tbody className="divide-y divide-slate-800">
                {docs.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-800/40">
                    <td className="px-4 py-3 font-medium text-slate-100">
                      <div>{doc.filename}</div>
                      {doc.error_message && (
                        <div className="text-xs text-rose-400">{doc.error_message}</div>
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
                        className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
                      >
                        {DOCUMENT_CATEGORIES.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.label}
                          </option>
                        ))}
                      </select>
                      {doc.category === 'others' && doc.category_description && (
                        <div className="mt-1 max-w-[180px] truncate text-[11px] text-slate-400">
                          {doc.category_description}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 uppercase text-xs text-slate-400">{doc.file_type}</td>
                    <td className="px-4 py-3 text-xs text-slate-400">
                      {formatBytes(doc.file_size)}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-300">{doc.chunk_count}</td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${
                          doc.status === 'failed'
                            ? 'bg-rose-500/20 text-rose-300'
                            : 'bg-emerald-500/20 text-emerald-300'
                        }`}
                      >
                        {doc.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-400">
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
                            className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-emerald-300"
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
                              className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-sky-300"
                            >
                              <Download className="h-4 w-4" />
                            </button>
                            {doc.status === 'failed' && (
                              <button
                                type="button"
                                aria-label={`Retry ${doc.filename}`}
                                onClick={() => retryMutation.mutate(doc.id)}
                                className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-amber-300"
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
                          className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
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
