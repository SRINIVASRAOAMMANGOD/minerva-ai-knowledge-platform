import { ChangeEvent, KeyboardEvent, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { BookOpen, Bot, Loader2, Plus, Send, User as UserIcon } from 'lucide-react';
import { chatApi } from '../api/chat';
import { extractErrorMessage } from '../api/client';
import { documentsApi } from '../api/documents';
import { MarkdownRenderer } from '../components/MarkdownRenderer';
import type { Message } from '../types/api';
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
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const { data: historyData, isLoading: historyLoading } = useQuery({
    queryKey: ['messages', activeConvId],
    queryFn: () => chatApi.getHistory(activeConvId!),
    enabled: Boolean(activeConvId),
  });

  const messages = activeConvId ? historyData?.items || optimisticMsgs : optimisticMsgs;

  useEffect(() => {
    setOptimisticMsgs([]);
    setError(null);
  }, [activeConvId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, sending]);

  const handleSend = async () => {
    const question = input.trim();
    if (!question || sending) return;

    setError(null);
    setInput('');
    setSending(true);

    const tempUserMsg: Message = {
      id: Date.now(),
      conversation_id: activeConvId || 0,
      role: 'user',
      content: question,
      sources: [],
      created_at: new Date().toISOString(),
    };
    setOptimisticMsgs((prev) => [...prev, tempUserMsg]);

    try {
      let targetConvId = activeConvId;
      if (!targetConvId) {
        const created = await chatApi.createConversation(question.slice(0, 60));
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
      setSending(false);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const handleChatUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || uploading) return;

    const validationError = validateClientFile(file);
    if (validationError) {
      setError(validationError);
      return;
    }

    setError(null);
    setUploadStatus(`Uploading ${file.name}...`);
    setUploading(true);
    try {
      let targetConvId = activeConvId;
      if (!targetConvId) {
        const created = await chatApi.createConversation(file.name);
        targetConvId = created.id;
        void queryClient.invalidateQueries({ queryKey: ['conversations'] });
        navigate(`/chat/${targetConvId}`, { replace: true });
      }
      const res = await documentsApi.upload(file);
      if (res.document_id && targetConvId) {
        await chatApi.attachDocument(targetConvId, res.document_id);
      }
      setUploadStatus(`Uploaded "${res.filename}" (${res.chunks} chunks).`);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    } catch (err) {
      setUploadStatus(null);
      setError(extractErrorMessage(err));
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="flex h-full flex-col">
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
                Upload PDF, TXT, or Markdown files in the Document Library, then ask grounded questions here.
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

          {error && (
            <div
              role="alert"
              className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300"
            >
              {error}
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </div>

      {/* Input Box */}
      <div className="border-t border-slate-800 bg-slate-900/60 p-4">
        {uploadStatus && (
          <div className="mx-auto mb-2 max-w-3xl rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs text-emerald-300">
            {uploadStatus}
          </div>
        )}
        <div className="mx-auto flex max-w-3xl items-end gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.txt,.md"
            onChange={(e) => void handleChatUpload(e)}
            className="hidden"
            aria-label="Upload document in chat"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            aria-label="Attach document"
            title="Upload PDF, TXT, or MD"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-slate-700 bg-slate-950 text-slate-300 transition hover:bg-slate-800 hover:text-white disabled:opacity-50"
          >
            {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
          </button>
          <textarea
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask a question... (Enter to send, Shift+Enter for new line)"
            aria-label="Message input"
            className="max-h-40 flex-1 resize-none rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={() => void handleSend()}
            disabled={!input.trim() || sending}
            aria-label="Send message"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-sky-600 text-white transition hover:bg-sky-500 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
