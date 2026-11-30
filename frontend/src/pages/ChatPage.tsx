import { ChangeEvent, KeyboardEvent, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowUp,
  BookOpen,
  Bot,
  Cpu,
  FileText,
  FolderOpen,
  Loader2,
  Plus,
  Search,
  Sparkles,
  Upload,
  User as UserIcon,
  X,
} from 'lucide-react';
import { chatApi } from '../api/chat';
import { extractErrorMessage } from '../api/client';
import { documentsApi } from '../api/documents';
import { modelsUsageApi } from '../api/modelsUsage';
import { MarkdownRenderer } from '../components/MarkdownRenderer';
import { useAuth } from '../contexts/AuthContext';
import type { DocumentItem, Message } from '../types/api';
import { DOCUMENT_CATEGORIES, getCategoryLabel } from '../utils/documentCategories';
import { validateClientFile } from '../utils/fileValidation';

export function ChatPage() {
  const { user, isGuest } = useAuth();
  const { conversationId } = useParams<{ conversationId?: string }>();
  const activeConvId = conversationId ? Number(conversationId) : null;
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [optimisticMsgs, setOptimisticMsgs] = useState<Message[]>([]);
  const [menuOpen, setMenuOpen] = useState(false);
  const [libraryModalOpen, setLibraryModalOpen] = useState(false);
  const [librarySearch, setLibrarySearch] = useState('');
  const [selectedModelId, setSelectedModelId] = useState<string>('');
  const [uploadCategory, setUploadCategory] = useState<string>('general');
  const [uploadCategoryDesc, setUploadCategoryDesc] = useState<string>('');
  const [uploadQueue, setUploadQueue] = useState<
    Array<{
      id: string;
      file: File;
      category: string;
      categoryDescription?: string;
      status: 'uploading' | 'completed' | 'failed';
      label: string;
      error?: string;
    }>
  >([]);

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const menuContainerRef = useRef<HTMLDivElement | null>(null);

  const { data: convMeta } = useQuery({
    queryKey: ['conversation', activeConvId],
    queryFn: () => chatApi.getConversation(activeConvId!),
    enabled: Boolean(activeConvId),
  });

  const { data: historyData, isLoading: historyLoading } = useQuery({
    queryKey: ['messages', activeConvId],
    queryFn: () => chatApi.getHistory(activeConvId!),
    enabled: Boolean(activeConvId),
  });

  const { data: attachedDocs = [] } = useQuery({
    queryKey: ['conv-docs', activeConvId],
    queryFn: () => chatApi.listConversationDocuments(activeConvId!),
    enabled: Boolean(activeConvId),
    refetchInterval: (query) => {
      const docs = query.state.data || [];
      return docs.some((d) => d.status === 'pending' || d.status === 'processing') ? 1500 : false;
    },
  });

  const { data: modelsData } = useQuery({
    queryKey: ['models'],
    queryFn: () => modelsUsageApi.getModels(),
  });

  const { data: usageData, refetch: refetchUsage } = useQuery({
    queryKey: ['usage'],
    queryFn: () => modelsUsageApi.getUsage(),
    staleTime: 0,
    refetchOnMount: 'always',
  });

  const { data: libraryData } = useQuery({
    queryKey: ['documents', 'picker', librarySearch],
    queryFn: () =>
      documentsApi.listLibrary({
        search: librarySearch.trim() || undefined,
        limit: 50,
        offset: 0,
      }),
    enabled: libraryModalOpen,
    staleTime: 0,
    refetchOnMount: 'always',
  });

  const messages = activeConvId ? historyData?.items || optimisticMsgs : optimisticMsgs;
  const currentAttachments: DocumentItem[] = activeConvId ? attachedDocs : [];
  const attachedIds = new Set(currentAttachments.map((d) => d.id));
  const isEmptyState = !historyLoading && messages.length === 0;

  useEffect(() => {
    if (!menuOpen) return;
    const handlePointerDown = (evt: MouseEvent) => {
      if (menuContainerRef.current && !menuContainerRef.current.contains(evt.target as Node)) {
        setMenuOpen(false);
      }
    };
    const handleEscape = (evt: globalThis.KeyboardEvent) => {
      if (evt.key === 'Escape') {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [menuOpen]);

  useEffect(() => {
    void refetchUsage();
  }, [activeConvId, refetchUsage]);

  useEffect(() => {
    if (activeConvId && convMeta?.model_id) {
      setSelectedModelId(convMeta.model_id);
    } else if (!activeConvId && modelsData?.default_model_id) {
      setSelectedModelId(modelsData.default_model_id);
    } else if (modelsData?.default_model_id) {
      setSelectedModelId((current) => current || modelsData.default_model_id);
    }
  }, [activeConvId, convMeta?.model_id, modelsData?.default_model_id]);

  useEffect(() => {
    setOptimisticMsgs([]);
    setError(null);
    setUploadStatus(null);
    setMenuOpen(false);
  }, [activeConvId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, sending]);

  const activeModel = modelsData?.models.find((m) => m.id === selectedModelId);
  const freeQuotaExhausted =
    usageData !== undefined &&
    activeModel?.is_free &&
    usageData.requests_remaining <= 0;
  const paidQuotaExhausted =
    usageData !== undefined &&
    activeModel &&
    !activeModel.is_free &&
    usageData.actor_type === 'user' &&
    usageData.paid_spend_usd >= usageData.paid_budget_usd;
  const isQuotaBlocked = Boolean(freeQuotaExhausted || paidQuotaExhausted);

  const hasUploadingOrIndexingQueue =
    uploading || uploadQueue.some((q) => q.status === 'uploading');
  const hasFailedQueue = uploadQueue.some((q) => q.status === 'failed');
  const hasPendingOrProcessingAttachment = currentAttachments.some(
    (d) => d.status === 'pending' || d.status === 'processing',
  );
  const hasFailedAttachment = currentAttachments.some((d) => d.status === 'failed');
  const isIndexingInProgress = hasUploadingOrIndexingQueue || hasPendingOrProcessingAttachment;
  const isIndexingFailed = hasFailedQueue || hasFailedAttachment;
  const isIndexingBlocked = isIndexingInProgress || isIndexingFailed;
  const isSendDisabled = !input.trim() || sending || isQuotaBlocked || isIndexingBlocked;

  const handleModelChange = async (newModelId: string) => {
    setSelectedModelId(newModelId);
    if (activeConvId) {
      try {
        await chatApi.updateConversationModel(activeConvId, newModelId);
        void queryClient.invalidateQueries({ queryKey: ['conversation', activeConvId] });
      } catch (err) {
        setError(extractErrorMessage(err));
      }
    }
  };

  const handleSend = async () => {
    const question = input.trim();
    if (!question || sending || isQuotaBlocked || isIndexingBlocked) return;

    setError(null);
    setMenuOpen(false);
    setInput('');
    setSending(true);

    const tempUserMsg: Message = {
      id: Date.now(),
      conversation_id: activeConvId || 0,
      role: 'user',
      content: question,
      sources: [],
      model_id: null,
      created_at: new Date().toISOString(),
    };
    setOptimisticMsgs((prev) => [...prev, tempUserMsg]);

    try {
      let targetConvId = activeConvId;
      if (!targetConvId) {
        const created = await chatApi.createConversation(
          question.slice(0, 60),
          selectedModelId || undefined,
        );
        targetConvId = created.id;
        void queryClient.invalidateQueries({ queryKey: ['conversations'] });
      }

      const requestId =
        typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;

      await chatApi.ask({
        question,
        conversation_id: targetConvId,
        request_id: requestId,
        model_id: selectedModelId || undefined,
      });

      if (!activeConvId && targetConvId) {
        navigate(`/chat/${targetConvId}`, { replace: true });
      }
      await queryClient.invalidateQueries({ queryKey: ['messages', targetConvId] });
      void queryClient.invalidateQueries({ queryKey: ['conversations'] });
      setOptimisticMsgs([]);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      await queryClient.invalidateQueries({ queryKey: ['usage'] });
      await refetchUsage();
      setSending(false);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!isSendDisabled) {
        void handleSend();
      }
    }
  };

  const processSingleChatUpload = async (
    itemId: string,
    file: File,
    category: string,
    categoryDesc: string | undefined,
    convIdRef: { current: number | null },
  ) => {
    setUploadQueue((prev) =>
      prev.map((q) =>
        q.id === itemId
          ? { ...q, status: 'uploading', label: `Uploading document: ${file.name}...`, error: undefined }
          : q,
      ),
    );

    const poller = window.setInterval(() => {
      void documentsApi
        .getUploadStatus(itemId)
        .then((st) => {
          if (st?.label) {
            setUploadQueue((prev) =>
              prev.map((q) => (q.id === itemId ? { ...q, label: `${st.label}: ${file.name}` } : q)),
            );
          }
        })
        .catch(() => { });
    }, 400);

    try {
      if (!convIdRef.current) {
        const created = await chatApi.createConversation(
          file.name,
          selectedModelId || undefined,
        );
        convIdRef.current = created.id;
        void queryClient.invalidateQueries({ queryKey: ['conversations'] });
        navigate(`/chat/${created.id}`, { replace: true });
      }
      const res = await documentsApi.upload(
        file,
        undefined,
        category,
        categoryDesc,
        itemId,
      );
      if (res.document_id && convIdRef.current) {
        await chatApi.attachDocument(convIdRef.current, res.document_id);
        await queryClient.invalidateQueries({ queryKey: ['conv-docs', convIdRef.current] });
      }
      const doneText = `Completed: "${res.filename}" (${res.chunks} chunks indexed).`;
      setUploadQueue((prev) =>
        prev.map((q) => (q.id === itemId ? { ...q, status: 'completed', label: doneText } : q)),
      );
      setUploadStatus(doneText);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    } catch (err) {
      const msg = extractErrorMessage(err);
      setUploadQueue((prev) =>
        prev.map((q) =>
          q.id === itemId ? { ...q, status: 'failed', label: `Failed: ${file.name}`, error: msg } : q,
        ),
      );
      setError(msg);
    } finally {
      window.clearInterval(poller);
    }
  };

  const handleChatUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    e.target.value = '';
    setMenuOpen(false);
    if (files.length === 0 || uploading) return;

    if (uploadCategory === 'others' && !uploadCategoryDesc.trim()) {
      setError('Please describe the document and its intended purpose when selecting Others.');
      return;
    }

    const cat = uploadCategory;
    const catDesc = cat === 'others' ? uploadCategoryDesc.trim() : undefined;
    const existingKeys = new Set(
      uploadQueue.map((q) => `${q.file.name}:${q.file.size}:${q.file.lastModified}`),
    );
    const validItems: Array<{
      id: string;
      file: File;
      category: string;
      categoryDescription?: string;
      status: 'uploading' | 'completed' | 'failed';
      label: string;
      error?: string;
    }> = [];

    for (const file of files) {
      const key = `${file.name}:${file.size}:${file.lastModified}`;
      if (existingKeys.has(key)) continue;
      existingKeys.add(key);

      const validationError = validateClientFile(file);
      const id =
        typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;
      if (validationError) {
        validItems.push({
          id,
          file,
          category: cat,
          categoryDescription: catDesc,
          status: 'failed',
          label: `Failed: ${file.name}`,
          error: validationError,
        });
        setError(validationError);
      } else {
        validItems.push({
          id,
          file,
          category: cat,
          categoryDescription: catDesc,
          status: 'uploading',
          label: `Uploading document: ${file.name}...`,
        });
      }
    }

    if (validItems.length === 0) return;
    setError(null);
    setUploadStatus(null);
    setUploadQueue((prev) => [...prev, ...validItems]);
    setUploading(true);

    const convIdRef = { current: activeConvId };
    try {
      for (const item of validItems) {
        if (item.status === 'failed') continue;
        await processSingleChatUpload(
          item.id,
          item.file,
          item.category,
          item.categoryDescription,
          convIdRef,
        );
      }
    } finally {
      setUploading(false);
    }
  };

  const handleRetryQueueItem = async (itemId: string) => {
    const item = uploadQueue.find((q) => q.id === itemId);
    if (!item || uploading) return;
    setError(null);
    setUploading(true);
    const convIdRef = { current: activeConvId };
    try {
      await processSingleChatUpload(
        item.id,
        item.file,
        item.category,
        item.categoryDescription,
        convIdRef,
      );
    } finally {
      setUploading(false);
    }
  };

  const handleAttachFromLibrary = async (doc: DocumentItem) => {
    if (attachedIds.has(doc.id)) return;
    setError(null);
    try {
      let targetConvId = activeConvId;
      if (!targetConvId) {
        const created = await chatApi.createConversation(
          doc.filename,
          selectedModelId || undefined,
        );
        targetConvId = created.id;
        void queryClient.invalidateQueries({ queryKey: ['conversations'] });
        navigate(`/chat/${targetConvId}`, { replace: true });
      }
      await chatApi.attachDocument(targetConvId, doc.id);
      await queryClient.invalidateQueries({ queryKey: ['conv-docs', targetConvId] });
      setLibraryModalOpen(false);
    } catch (err) {
      setError(extractErrorMessage(err));
    }
  };

  const handleDetach = async (docId: number) => {
    if (!activeConvId) return;
    try {
      await chatApi.detachDocument(activeConvId, docId);
      await queryClient.invalidateQueries({ queryKey: ['conv-docs', activeConvId] });
    } catch (err) {
      setError(extractErrorMessage(err));
    }
  };

  const handleRetryAttachment = async (docId: number) => {
    setError(null);
    try {
      await documentsApi.retry(docId);
      if (activeConvId) {
        await queryClient.invalidateQueries({ queryKey: ['conv-docs', activeConvId] });
      }
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    } catch (err) {
      setError(extractErrorMessage(err));
    }
  };

  const composerCard = (
    <div className="w-full max-w-3xl space-y-2.5">
      {isQuotaBlocked && (
        <div
          role="alert"
          className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800 backdrop-blur-md dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200"
        >
          Quota exhausted for the selected model.
          {usageData?.reset_at &&
            ` Resets when session expires (${new Date(usageData.reset_at).toLocaleTimeString()}).`}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700 backdrop-blur-md dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
        >
          {error}
        </div>
      )}

      {uploadQueue.length > 0 && (
        <div className="space-y-1.5">
          {uploadQueue.map((item) => (
            <div
              key={item.id}
              className={`flex items-center justify-between gap-2 rounded-2xl border px-3.5 py-2 text-xs backdrop-blur-md ${item.status === 'failed'
                  ? 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200'
                  : item.status === 'completed'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200'
                    : 'border-indigo-200 bg-indigo-50 text-indigo-700 dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-200'
                }`}
            >
              <div className="flex min-w-0 items-center gap-2">
                {item.status === 'uploading' && (
                  <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-500 dark:text-indigo-400" />
                )}
                <span className="truncate">{item.label}</span>
                {item.error && (
                  <span className="truncate text-[11px] text-rose-600 dark:text-rose-300">({item.error})</span>
                )}
              </div>
              <div className="flex shrink-0 items-center gap-1.5">
                {item.status === 'failed' && (
                  <button
                    type="button"
                    aria-label={`Retry upload ${item.file.name}`}
                    onClick={() => void handleRetryQueueItem(item.id)}
                    className="rounded-lg border border-rose-300 bg-rose-100 px-2 py-0.5 text-[11px] font-medium text-rose-800 hover:bg-rose-200 dark:border-rose-400/40 dark:bg-rose-500/20 dark:text-rose-100 dark:hover:bg-rose-500/30"
                  >
                    Retry
                  </button>
                )}
                <button
                  type="button"
                  aria-label={`Dismiss upload ${item.file.name}`}
                  onClick={() =>
                    setUploadQueue((prev) => prev.filter((q) => q.id !== item.id))
                  }
                  className="rounded-full p-0.5 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-white"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {isIndexingInProgress && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs text-indigo-700 backdrop-blur-md dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-200"
        >
          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-500 dark:text-indigo-400" />
          <span>Indexing document(s)... Prompt submission will unlock once indexing completes.</span>
        </div>
      )}

      {isIndexingFailed && !isIndexingInProgress && (
        <div
          role="alert"
          className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700 backdrop-blur-md dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
        >
          Document indexing failed. Retry or remove the failed document before sending a prompt.
        </div>
      )}

      {uploadStatus && uploadQueue.length === 0 && (
        <div className="flex items-center gap-2 rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs text-indigo-700 backdrop-blur-md dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-200">
          {uploading && <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-500 dark:text-indigo-400" />}
          <span>{uploadStatus}</span>
        </div>
      )}

      <div className="relative rounded-3xl border border-zinc-200 bg-white/95 p-3 shadow-lg shadow-zinc-200/60 backdrop-blur-xl transition focus-within:border-indigo-500/50 dark:border-white/[0.1] dark:bg-zinc-900/90 dark:shadow-2xl dark:shadow-black/50">
        {currentAttachments.length > 0 && (
          <div className="mb-2.5 flex flex-wrap gap-1.5 px-1">
            {currentAttachments.map((doc) => (
              <span
                key={doc.id}
                className="inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-1 text-[11px] text-zinc-800 dark:border-white/[0.08] dark:bg-zinc-950/80 dark:text-zinc-200"
              >
                <FileText className="h-3 w-3 text-indigo-500 dark:text-indigo-400" />
                <span className="max-w-[160px] truncate font-medium">{doc.filename}</span>
                <span className="rounded-full bg-indigo-50 px-1.5 py-0.5 text-[10px] text-indigo-700 dark:bg-zinc-800 dark:text-indigo-300">
                  {getCategoryLabel(doc.category)}
                </span>
                <span className="text-[10px] text-zinc-500">({doc.status})</span>
                {doc.status === 'failed' && (
                  <button
                    type="button"
                    aria-label={`Retry indexing ${doc.filename}`}
                    onClick={() => void handleRetryAttachment(doc.id)}
                    className="rounded-full border border-rose-300 bg-rose-100 px-1.5 py-0.5 text-[10px] font-medium text-rose-700 hover:bg-rose-200 dark:border-rose-400/40 dark:bg-rose-500/20 dark:text-rose-200 dark:hover:bg-rose-500/30"
                  >
                    Retry
                  </button>
                )}
                <button
                  type="button"
                  aria-label={`Remove attachment ${doc.filename}`}
                  onClick={() => void handleDetach(doc.id)}
                  className="ml-0.5 rounded-full p-0.5 text-zinc-400 transition hover:bg-zinc-200 hover:text-rose-600 dark:hover:bg-zinc-800 dark:hover:text-rose-300"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept=".pdf,.txt,.md"
          onChange={(e) => void handleChatUpload(e)}
          className="hidden"
          aria-label="Upload document in chat"
        />

        <textarea
          rows={isEmptyState ? 2 : 1}
          value={input}
          onChange={(e) => {
            if (menuOpen) setMenuOpen(false);
            setInput(e.target.value);
          }}
          onKeyDown={handleKeyDown}
          placeholder="Ask a question about your uploaded documents..."
          aria-label="Message input"
          className="max-h-40 w-full resize-none bg-transparent px-2 py-1.5 text-sm text-zinc-900 placeholder-zinc-400 focus:outline-none dark:text-zinc-100 dark:placeholder-zinc-500"
        />

        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex items-center gap-1.5">
            <div ref={menuContainerRef} className="relative">
              <button
                type="button"
                onClick={() => setMenuOpen((o) => !o)}
                disabled={uploading}
                aria-label="Attach document"
                title="Attach document"
                className="flex h-8 w-8 items-center justify-center rounded-full border border-zinc-200 bg-zinc-100 text-zinc-600 transition hover:border-zinc-300 hover:bg-zinc-200 hover:text-zinc-900 dark:border-white/[0.08] dark:bg-zinc-800/80 dark:text-zinc-300 dark:hover:border-white/[0.16] dark:hover:bg-zinc-800 dark:hover:text-white disabled:opacity-50"
              >
                {uploading ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Plus className="h-4 w-4" />
                )}
              </button>

              {menuOpen && (
                <div className="absolute bottom-11 left-0 z-20 w-72 space-y-2 rounded-2xl border border-zinc-200 bg-white p-3 shadow-xl backdrop-blur-xl dark:border-white/[0.1] dark:bg-zinc-900/95 dark:shadow-2xl">
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-zinc-500 dark:text-zinc-400">
                      Document Purpose / Category
                    </label>
                    <select
                      aria-label="Document category"
                      value={uploadCategory}
                      onChange={(e) => setUploadCategory(e.target.value)}
                      className="w-full rounded-xl border border-zinc-200 bg-zinc-50 px-2.5 py-1.5 text-xs text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-950 dark:text-zinc-100"
                    >
                      {DOCUMENT_CATEGORIES.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  {uploadCategory === 'others' && (
                    <div>
                      <textarea
                        rows={2}
                        value={uploadCategoryDesc}
                        onChange={(e) => setUploadCategoryDesc(e.target.value)}
                        placeholder="Describe the document and its intended purpose..."
                        aria-label="Custom document purpose description"
                        className="w-full rounded-xl border border-zinc-200 bg-zinc-50 px-2.5 py-1.5 text-xs text-zinc-900 placeholder-zinc-400 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-950 dark:text-zinc-100 dark:placeholder-zinc-500"
                      />
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      fileInputRef.current?.click();
                    }}
                    className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-xs text-zinc-700 transition hover:bg-zinc-100 dark:text-zinc-200 dark:hover:bg-zinc-800"
                  >
                    <Upload className="h-3.5 w-3.5 text-indigo-500 dark:text-indigo-400" />
                    Upload from device
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      setLibraryModalOpen(true);
                    }}
                    className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-xs text-zinc-700 transition hover:bg-zinc-100 dark:text-zinc-200 dark:hover:bg-zinc-800"
                  >
                    <FolderOpen className="h-3.5 w-3.5 text-emerald-500 dark:text-emerald-400" />
                    Choose from Document Library
                  </button>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                setLibraryModalOpen(true);
              }}
              className="hidden items-center gap-1.5 rounded-full border border-zinc-200 bg-zinc-100 px-2.5 py-1 text-[11px] font-medium text-zinc-700 transition hover:border-zinc-300 hover:text-zinc-950 dark:border-white/[0.08] dark:bg-zinc-800/60 dark:text-zinc-300 dark:hover:border-white/[0.16] dark:hover:text-white sm:inline-flex"
            >
              <FolderOpen className="h-3 w-3 text-emerald-500 dark:text-emerald-400" />
              Library
            </button>

            <div className="flex items-center gap-1.5 rounded-full border border-zinc-200 bg-zinc-100 px-2.5 py-1 text-[11px] text-zinc-700 dark:border-white/[0.08] dark:bg-zinc-800/60 dark:text-zinc-300">
              <Cpu className="h-3 w-3 text-indigo-500 dark:text-indigo-400" />
              <select
                id="model-select"
                aria-label="Select model"
                value={selectedModelId}
                onChange={(e) => void handleModelChange(e.target.value)}
                className="max-w-[min(62vw,240px)] bg-transparent text-[11px] font-medium text-zinc-800 focus:outline-none dark:text-zinc-200"
              >
                {(modelsData?.models || []).map((m) => {
                  const compactName = m.display_name.replace(/^(NVIDIA|Google|Anthropic) /, '');
                  const modelLabel = isGuest
                    ? compactName.replace(' (Free)', ' · Free')
                    : m.display_name;
                  const accessLabel = !m.eligible
                    ? isGuest
                      ? ' · Sign in'
                      : ' (Sign in required)'
                    : '';

                  return (
                    <option
                      key={m.id}
                      value={m.id}
                      disabled={!m.eligible}
                      className="bg-white text-zinc-900 dark:bg-zinc-900 dark:text-zinc-100"
                    >
                      {modelLabel}{accessLabel}
                    </option>
                  );
                })}
              </select>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void handleSend()}
            disabled={isSendDisabled}
            aria-label="Send message"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-zinc-950 text-white transition hover:bg-zinc-800 disabled:bg-zinc-200 disabled:text-zinc-400 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 dark:disabled:bg-zinc-800 dark:disabled:text-zinc-500"
          >
            <ArrowUp className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className={`flex h-full flex-col ${isEmptyState ? 'ambient-mesh bg-white dark:bg-zinc-950' : 'bg-white dark:bg-zinc-950'}`}>
      {/* Minimal Status Strip */}
      <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-2 text-[11px] text-zinc-500 dark:border-white/[0.05] dark:text-zinc-400 lg:px-6">
        <div className="truncate font-medium text-zinc-700 dark:text-zinc-300">
          {convMeta?.title || 'New Conversation'}
        </div>
        {usageData && (
          <div className="rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-0.5 text-[11px] text-zinc-700 dark:border-white/[0.08] dark:bg-zinc-900/70 dark:text-zinc-300">
            Quota: {usageData.requests_used}/{usageData.requests_limit} free requests
          </div>
        )}
      </div>

      {isEmptyState ? (
        <div className="flex flex-1 flex-col items-center justify-center px-4 py-10">
          <div className="mb-8 max-w-2xl text-center">
            <div className="mx-auto mb-4 inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-white/90 px-3 py-1 text-[11px] font-medium tracking-wide text-zinc-700 shadow-xs backdrop-blur-md dark:border-white/[0.1] dark:bg-zinc-900/70 dark:text-zinc-300">
              <Sparkles className="h-3 w-3 text-indigo-500 dark:text-indigo-400" />
              MINERVA · MULTI-DOMAIN RAG KNOWLEDGE SYSTEM
            </div>
            <h1 className="text-3xl font-semibold tracking-tight text-zinc-900 dark:text-white sm:text-4xl">
              {user?.full_name
                ? `What knowledge would you like to explore, ${user.full_name.split(' ')[0]}?`
                : 'What knowledge would you like to explore?'}
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-zinc-600 dark:text-zinc-300">
              Upload your documents and ask questions. MINERVA retrieves relevant information from
              your knowledge sources and generates contextual, grounded answers using RAG Technology.
            </p>
            <p className="mt-1.5 text-xs text-zinc-500 dark:text-zinc-400">
              Upload documents or select from your library to get started.
            </p>
          </div>
          {composerCard}
        </div>
      ) : (
        <>
          <div className="flex-1 overflow-y-auto px-4 py-6">
            <div className="mx-auto max-w-3xl space-y-5">
              {historyLoading ? (
                <div className="flex items-center justify-center py-12 text-sm text-zinc-500 dark:text-zinc-400">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo-500 dark:text-indigo-400" />
                  Loading conversation...
                </div>
              ) : (
                messages.map((msg) => {
                  const isUser = msg.role === 'user';
                  return (
                    <div
                      key={msg.id}
                      className={`flex gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}
                    >
                      {!isUser && (
                        <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-xl border border-zinc-200 bg-zinc-50 text-indigo-600 dark:border-white/[0.08] dark:bg-zinc-900 dark:text-indigo-400">
                          <Bot className="h-4 w-4" />
                        </div>
                      )}

                      <div
                        className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${isUser
                            ? 'bg-indigo-600 text-white shadow-sm'
                            : 'border border-zinc-200 bg-zinc-50 text-zinc-900 dark:border-white/[0.08] dark:bg-zinc-900/70 dark:text-zinc-100'
                          }`}
                      >
                        {isUser ? (
                          <p className="whitespace-pre-wrap">{msg.content}</p>
                        ) : (
                          <>
                            <MarkdownRenderer content={msg.content} />
                            {msg.sources && msg.sources.length > 0 && (
                              <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-zinc-200 pt-2.5 dark:border-white/[0.08]">
                                <BookOpen className="h-3.5 w-3.5 text-zinc-500 dark:text-zinc-400" />
                                {msg.sources.map((src) => (
                                  <span
                                    key={src}
                                    className="rounded-full border border-zinc-200 bg-white px-2.5 py-0.5 text-[11px] text-indigo-700 dark:border-white/[0.06] dark:bg-zinc-950/70 dark:text-indigo-300"
                                  >
                                    {src}
                                  </span>
                                ))}
                              </div>
                            )}
                          </>
                        )}
                      </div>

                      {isUser && (
                        <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-xl border border-zinc-200 bg-zinc-100 text-zinc-700 dark:border-white/[0.08] dark:bg-zinc-800 dark:text-zinc-300">
                          <UserIcon className="h-4 w-4" />
                        </div>
                      )}
                    </div>
                  );
                })
              )}

              {sending && (
                <div className="flex items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400">
                  <Loader2 className="h-4 w-4 animate-spin text-indigo-500 dark:text-indigo-400" />
                  Searching documents and generating answer...
                </div>
              )}

              <div ref={bottomRef} />
            </div>
          </div>

          <div className="flex justify-center border-t border-zinc-200 bg-white/90 px-4 py-3 backdrop-blur-md dark:border-white/[0.06] dark:bg-zinc-950/80">
            {composerCard}
          </div>
        </>
      )}

      {/* Document Library Selector Modal */}
      {libraryModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs dark:bg-black/75">
          <div className="w-full max-w-lg rounded-2xl border border-zinc-200 bg-white p-5 shadow-2xl dark:border-white/[0.1] dark:bg-zinc-900/95">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
                Attach from Document Library
              </h3>
              <button
                type="button"
                aria-label="Close library picker"
                onClick={() => setLibraryModalOpen(false)}
                className="rounded-lg p-1 text-zinc-500 transition hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="relative mb-3">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-zinc-400 dark:text-zinc-500" />
              <input
                type="text"
                value={librarySearch}
                onChange={(e) => setLibrarySearch(e.target.value)}
                placeholder="Search your library..."
                aria-label="Search library picker"
                className="w-full rounded-xl border border-zinc-200 bg-zinc-50 py-1.5 pl-8 pr-3 text-xs text-zinc-900 placeholder-zinc-400 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-950 dark:text-zinc-100 dark:placeholder-zinc-500"
              />
            </div>

            <div className="max-h-64 space-y-1.5 overflow-y-auto">
              {(libraryData?.items || []).length === 0 ? (
                <div className="py-8 text-center text-xs text-zinc-500 dark:text-zinc-400">
                  No documents available in your library.
                </div>
              ) : (
                (libraryData?.items || []).map((doc) => {
                  const already = attachedIds.has(doc.id);
                  return (
                    <div
                      key={doc.id}
                      className="flex items-center justify-between rounded-xl border border-zinc-200 bg-zinc-50 px-3 py-2 text-xs dark:border-white/[0.06] dark:bg-zinc-950/70"
                    >
                      <div className="truncate pr-2">
                        <div className="truncate font-medium text-zinc-900 dark:text-zinc-100">{doc.filename}</div>
                        <div className="text-[11px] text-zinc-500 dark:text-zinc-400">
                          {doc.file_type.toUpperCase()} • {doc.status} •{' '}
                          {getCategoryLabel(doc.category)}
                        </div>
                      </div>
                      <button
                        type="button"
                        disabled={already || doc.status === 'failed'}
                        onClick={() => void handleAttachFromLibrary(doc)}
                        className="shrink-0 rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white transition hover:bg-indigo-500 disabled:bg-zinc-200 disabled:text-zinc-400 dark:disabled:bg-zinc-800 dark:disabled:text-zinc-500"
                      >
                        {already ? 'Attached' : 'Attach'}
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
