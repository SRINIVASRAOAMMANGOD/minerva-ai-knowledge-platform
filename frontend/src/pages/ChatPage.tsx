import { ChangeEvent, KeyboardEvent, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BookOpen,
  Bot,
  Cpu,
  FileText,
  FolderOpen,
  Loader2,
  Plus,
  Search,
  Send,
  Upload,
  User as UserIcon,
  X,
} from 'lucide-react';
import { chatApi } from '../api/chat';
import { extractErrorMessage } from '../api/client';
import { documentsApi } from '../api/documents';
import { modelsUsageApi } from '../api/modelsUsage';
import { MarkdownRenderer } from '../components/MarkdownRenderer';
import type { DocumentItem, Message } from '../types/api';
import { DOCUMENT_CATEGORIES, getCategoryLabel } from '../utils/documentCategories';
import { validateClientFile } from '../utils/fileValidation';

export function ChatPage() {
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
  const [failedUploadFile, setFailedUploadFile] = useState<File | null>(null);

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

  // Close attachment menu on outside click or Escape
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

  // Sync model selector with conversation model or default
  useEffect(() => {
    void refetchUsage();
  }, [activeConvId, refetchUsage]);

  useEffect(() => {
    if (activeConvId && convMeta?.model_id) {
      setSelectedModelId(convMeta.model_id);
    } else if (!activeConvId && modelsData?.default_model_id) {
      setSelectedModelId(modelsData.default_model_id);
    } else if (!selectedModelId && modelsData?.default_model_id) {
      setSelectedModelId(modelsData.default_model_id);
    }
  }, [activeConvId, convMeta?.model_id, modelsData?.default_model_id, selectedModelId]);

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
    if (!question || sending || isQuotaBlocked) return;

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
      void handleSend();
    }
  };

  const processChatFileUpload = async (file: File) => {
    if (uploading) return;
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
    setFailedUploadFile(null);
    const uploadId =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random()}`;
    setUploadStatus(`Uploading document: ${file.name}...`);
    setUploading(true);

    const poller = window.setInterval(() => {
      void documentsApi
        .getUploadStatus(uploadId)
        .then((st) => {
          if (st?.label) {
            setUploadStatus(`${st.label}: ${file.name}`);
          }
        })
        .catch(() => {});
    }, 400);

    try {
      let targetConvId = activeConvId;
      if (!targetConvId) {
        const created = await chatApi.createConversation(
          file.name,
          selectedModelId || undefined,
        );
        targetConvId = created.id;
        void queryClient.invalidateQueries({ queryKey: ['conversations'] });
        navigate(`/chat/${targetConvId}`, { replace: true });
      }
      const res = await documentsApi.upload(
        file,
        undefined,
        uploadCategory,
        uploadCategory === 'others' ? uploadCategoryDesc.trim() : undefined,
        uploadId,
      );
      if (res.document_id && targetConvId) {
        await chatApi.attachDocument(targetConvId, res.document_id);
        await queryClient.invalidateQueries({ queryKey: ['conv-docs', targetConvId] });
      }
      setUploadStatus(`Completed: "${res.filename}" (${res.chunks} chunks indexed).`);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    } catch (err) {
      setUploadStatus(null);
      setFailedUploadFile(file);
      setError(extractErrorMessage(err));
    } finally {
      window.clearInterval(poller);
      setUploading(false);
    }
  };

  const handleChatUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    setMenuOpen(false);
    if (!file) return;
    await processChatFileUpload(file);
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

  return (
    <div className="flex h-full flex-col">
      {/* Top Bar with Model Selector */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900/40 px-4 py-2.5">
        <div className="flex items-center gap-2 text-xs text-slate-300">
          <Cpu className="h-4 w-4 text-sky-400" />
          <label htmlFor="model-select" className="font-medium">
            Model:
          </label>
          <select
            id="model-select"
            aria-label="Select model"
            value={selectedModelId}
            onChange={(e) => void handleModelChange(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            {(modelsData?.models || []).map((m) => (
              <option key={m.id} value={m.id} disabled={!m.eligible}>
                {m.display_name} {!m.eligible ? '(Sign in required)' : ''}
              </option>
            ))}
          </select>
        </div>

        {usageData && (
          <div className="text-[11px] text-slate-400">
            Quota: {usageData.requests_used}/{usageData.requests_limit} free requests
          </div>
        )}
      </div>

      {/* Message List */}
      <div className="flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-5">
          {historyLoading ? (
            <div className="flex items-center justify-center py-12 text-sm text-slate-400">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              Loading conversation...
            </div>
          ) : messages.length === 0 ? (
            <div className="py-16 text-center">
              <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-sky-500/15 text-sky-400">
                <Bot className="h-6 w-6" />
              </div>
              <h2 className="text-lg font-semibold text-slate-100">
                Ask anything about your documents
              </h2>
              <p className="mt-1 text-sm text-slate-400">
                Click <strong>+</strong> below to upload a new file or attach one from your Document Library.
              </p>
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
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-sky-500/20 text-sky-400">
                      <Bot className="h-4 w-4" />
                    </div>
                  )}

                  <div
                    className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm ${
                      isUser
                        ? 'bg-sky-600 text-white'
                        : 'border border-slate-800 bg-slate-900 text-slate-100'
                    }`}
                  >
                    {isUser ? (
                      <p className="whitespace-pre-wrap">{msg.content}</p>
                    ) : (
                      <>
                        <MarkdownRenderer content={msg.content} />
                        {msg.sources && msg.sources.length > 0 && (
                          <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-800 pt-2.5">
                            <BookOpen className="h-3.5 w-3.5 text-slate-400" />
                            {msg.sources.map((src) => (
                              <span
                                key={src}
                                className="rounded-md bg-slate-800 px-2 py-0.5 text-[11px] text-sky-300"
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
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-slate-800 text-slate-300">
                      <UserIcon className="h-4 w-4" />
                    </div>
                  )}
                </div>
              );
            })
          )}

          {sending && (
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
              Searching documents and generating answer...
            </div>
          )}

          {isQuotaBlocked && (
            <div
              role="alert"
              className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-300"
            >
              Quota exhausted for the selected model.
              {usageData?.reset_at && ` Resets when session expires (${new Date(usageData.reset_at).toLocaleTimeString()}).`}
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300"
            >
              <span>{error}</span>
              {failedUploadFile && (
                <button
                  type="button"
                  onClick={() => void processChatFileUpload(failedUploadFile)}
                  className="shrink-0 rounded-md border border-rose-400/50 bg-rose-500/20 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-500/30"
                >
                  Retry upload
                </button>
              )}
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </div>

      {/* Composer + Attachments */}
      <div className="border-t border-slate-800 bg-slate-900/60 p-4">
        {currentAttachments.length > 0 && (
          <div className="mx-auto mb-2.5 flex max-w-3xl flex-wrap gap-2">
            {currentAttachments.map((doc) => (
              <span
                key={doc.id}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-200"
              >
                <FileText className="h-3.5 w-3.5 text-sky-400" />
                <span>{doc.filename}</span>
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-sky-300">
                  {getCategoryLabel(doc.category)}
                </span>
                <span className="text-[10px] text-slate-400">({doc.status})</span>
                <button
                  type="button"
                  aria-label={`Remove attachment ${doc.filename}`}
                  onClick={() => void handleDetach(doc.id)}
                  className="ml-0.5 rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-rose-300"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        {uploadStatus && (
          <div className="mx-auto mb-2 max-w-3xl rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs text-emerald-300">
            {uploadStatus}
          </div>
        )}

        <div className="relative mx-auto flex max-w-3xl items-end gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.txt,.md"
            onChange={(e) => void handleChatUpload(e)}
            className="hidden"
            aria-label="Upload document in chat"
          />

          <div ref={menuContainerRef} className="relative">
            <button
              type="button"
              onClick={() => setMenuOpen((o) => !o)}
              disabled={uploading}
              aria-label="Attach document"
              title="Attach document"
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-slate-700 bg-slate-950 text-slate-300 transition hover:bg-slate-800 hover:text-white disabled:opacity-50"
            >
              {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
            </button>

            {menuOpen && (
              <div className="absolute bottom-12 left-0 z-20 w-72 rounded-xl border border-slate-700 bg-slate-900 p-2.5 shadow-xl space-y-2">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Document Purpose / Category
                  </label>
                  <select
                    aria-label="Document category"
                    value={uploadCategory}
                    onChange={(e) => setUploadCategory(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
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
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
                    />
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    fileInputRef.current?.click();
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs text-slate-200 hover:bg-slate-800"
                >
                  <Upload className="h-3.5 w-3.5 text-sky-400" />
                  Upload from device
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    setLibraryModalOpen(true);
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs text-slate-200 hover:bg-slate-800"
                >
                  <FolderOpen className="h-3.5 w-3.5 text-emerald-400" />
                  Choose from Document Library
                </button>
              </div>
            )}
          </div>

          <textarea
            rows={1}
            value={input}
            onChange={(e) => {
              if (menuOpen) setMenuOpen(false);
              setInput(e.target.value);
            }}
            onKeyDown={handleKeyDown}
            placeholder="Ask a question... (Enter to send, Shift+Enter for new line)"
            aria-label="Message input"
            className="max-h-40 flex-1 resize-none rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={() => void handleSend()}
            disabled={!input.trim() || sending || isQuotaBlocked}
            aria-label="Send message"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-sky-600 text-white transition hover:bg-sky-500 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Document Library Selector Modal */}
      {libraryModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-5 shadow-2xl">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">
                Attach from Document Library
              </h3>
              <button
                type="button"
                aria-label="Close library picker"
                onClick={() => setLibraryModalOpen(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="relative mb-3">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-500" />
              <input
                type="text"
                value={librarySearch}
                onChange={(e) => setLibrarySearch(e.target.value)}
                placeholder="Search your library..."
                aria-label="Search library picker"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-8 pr-3 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div className="max-h-64 space-y-1.5 overflow-y-auto">
              {(libraryData?.items || []).length === 0 ? (
                <div className="py-8 text-center text-xs text-slate-400">
                  No documents available in your library.
                </div>
              ) : (
                (libraryData?.items || []).map((doc) => {
                  const already = attachedIds.has(doc.id);
                  return (
                    <div
                      key={doc.id}
                      className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs"
                    >
                      <div className="truncate pr-2">
                        <div className="truncate font-medium text-slate-100">{doc.filename}</div>
                        <div className="text-[11px] text-slate-400">
                          {doc.file_type.toUpperCase()} • {doc.status} • {getCategoryLabel(doc.category)}
                        </div>
                      </div>
                      <button
                        type="button"
                        disabled={already || doc.status === 'failed'}
                        onClick={() => void handleAttachFromLibrary(doc)}
                        className="shrink-0 rounded-md bg-sky-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-sky-500 disabled:bg-slate-800 disabled:text-slate-500"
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
