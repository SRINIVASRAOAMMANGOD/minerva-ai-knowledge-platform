import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BarChart3,
  Check,
  FileText,
  LogOut,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  Settings,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { chatApi } from '../api/chat';
import { useAuth } from '../contexts/AuthContext';

interface SidebarProps {
  isOpen: boolean;
  onClose: () => void;
}

export function Sidebar({ isOpen, onClose }: SidebarProps) {
  const { user, isGuest, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState('');

  const { data: convData, isLoading } = useQuery({
    queryKey: ['conversations'],
    queryFn: () => chatApi.listConversations(50, 0),
  });

  const createMutation = useMutation({
    mutationFn: () => chatApi.createConversation('New Conversation'),
    onSuccess: (conv) => {
      void queryClient.invalidateQueries({ queryKey: ['conversations'] });
      navigate(`/chat/${conv.id}`);
      onClose();
    },
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: number; title: string }) =>
      chatApi.renameConversation(id, title),
    onSuccess: () => {
      setEditingId(null);
      void queryClient.invalidateQueries({ queryKey: ['conversations'] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => chatApi.deleteConversation(id),
    onSuccess: (_, deletedId) => {
      void queryClient.invalidateQueries({ queryKey: ['conversations'] });
      if (location.pathname === `/chat/${deletedId}`) {
        navigate('/chat');
      }
    },
  });

  const conversations = (convData?.items || []).filter((c) =>
    c.title.toLowerCase().includes(search.trim().toLowerCase()),
  );

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-slate-800 bg-slate-900 transition-transform duration-200 lg:static lg:translate-x-0 ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Branding */}
        <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3.5">
          <Link to="/chat" className="flex items-center gap-2.5" onClick={onClose}>
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/20 text-sky-400">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-semibold text-slate-100">DevDocs RAG</div>
              <div className="text-[11px] text-slate-400">
                {isGuest ? 'Guest Session' : 'Knowledge Platform'}
              </div>
            </div>
          </Link>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* New Conversation */}
        <div className="p-3">
          <button
            type="button"
            onClick={() => createMutation.mutate()}
            disabled={createMutation.isPending}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-sky-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-sky-500 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            New Conversation
          </button>
        </div>

        {/* Search */}
        <div className="px-3 pb-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search conversations..."
              aria-label="Search conversations"
              className="w-full rounded-lg border border-slate-800 bg-slate-950 py-1.5 pl-8 pr-3 text-xs text-slate-200 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
        </div>

        {/* Conversation History */}
        <div className="flex-1 overflow-y-auto px-2 py-1">
          <div className="px-2 py-1 text-[11px] font-medium uppercase tracking-wider text-slate-500">
            Conversations
          </div>
          {isLoading ? (
            <div className="px-2 py-3 text-xs text-slate-500">Loading conversations...</div>
          ) : conversations.length === 0 ? (
            <div className="px-2 py-3 text-xs text-slate-500">No conversations yet.</div>
          ) : (
            <ul className="space-y-0.5">
              {conversations.map((conv) => {
                const active = location.pathname === `/chat/${conv.id}`;
                return (
                  <li key={conv.id} className="group flex items-center gap-1">
                    {editingId === conv.id ? (
                      <form
                        className="flex flex-1 items-center gap-1 px-1 py-1"
                        onSubmit={(e) => {
                          e.preventDefault();
                          if (editTitle.trim()) {
                            renameMutation.mutate({ id: conv.id, title: editTitle.trim() });
                          }
                        }}
                      >
                        <input
                          type="text"
                          value={editTitle}
                          onChange={(e) => setEditTitle(e.target.value)}
                          autoFocus
                          className="w-full rounded border border-sky-500 bg-slate-950 px-2 py-1 text-xs text-slate-100 focus:outline-none"
                        />
                        <button
                          type="submit"
                          aria-label="Save title"
                          className="rounded p-1 text-emerald-400 hover:bg-slate-800"
                        >
                          <Check className="h-3.5 w-3.5" />
                        </button>
                      </form>
                    ) : (
                      <>
                        <Link
                          to={`/chat/${conv.id}`}
                          onClick={onClose}
                          className={`flex flex-1 items-center gap-2 truncate rounded-lg px-2.5 py-2 text-xs transition ${
                            active
                              ? 'bg-slate-800 font-medium text-sky-300'
                              : 'text-slate-300 hover:bg-slate-800/60'
                          }`}
                        >
                          <MessageSquare className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                          <span className="truncate">{conv.title}</span>
                        </Link>
                        <button
                          type="button"
                          aria-label={`Rename ${conv.title}`}
                          onClick={() => {
                            setEditingId(conv.id);
                            setEditTitle(conv.title);
                          }}
                          className="hidden rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 group-hover:block"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${conv.title}`}
                          onClick={() => deleteMutation.mutate(conv.id)}
                          className="hidden rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400 group-hover:block"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* Navigation & Profile Footer */}
        <div className="border-t border-slate-800 p-2 space-y-1">
          <Link
            to="/documents"
            onClick={onClose}
            className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
              location.pathname === '/documents'
                ? 'bg-slate-800 text-sky-300'
                : 'text-slate-300 hover:bg-slate-800/60'
            }`}
          >
            <FileText className="h-4 w-4" />
            Document Library
          </Link>

          <Link
            to="/usage"
            onClick={onClose}
            className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
              location.pathname === '/usage'
                ? 'bg-slate-800 text-sky-300'
                : 'text-slate-300 hover:bg-slate-800/60'
            }`}
          >
            <BarChart3 className="h-4 w-4" />
            Usage &amp; Quotas
          </Link>

          {user ? (
            <Link
              to="/profile"
              onClick={onClose}
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                location.pathname === '/profile'
                  ? 'bg-slate-800 text-sky-300'
                  : 'text-slate-300 hover:bg-slate-800/60'
              }`}
            >
              <Settings className="h-4 w-4" />
              <span className="truncate">{user.full_name || user.email}</span>
            </Link>
          ) : (
            <div className="flex gap-1.5 px-1 py-1">
              <Link
                to="/login"
                onClick={onClose}
                className="flex-1 rounded-lg border border-slate-700 py-1.5 text-center text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                Sign In
              </Link>
              <Link
                to="/register"
                onClick={onClose}
                className="flex-1 rounded-lg bg-sky-600/20 py-1.5 text-center text-xs font-medium text-sky-300 hover:bg-sky-600/30"
              >
                Register
              </Link>
            </div>
          )}

          <button
            type="button"
            onClick={() => void handleLogout()}
            className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-800/60 hover:text-rose-300"
          >
            <LogOut className="h-4 w-4" />
            {isGuest ? 'End Guest Session' : 'Logout'}
          </button>
        </div>
      </aside>
    </>
  );
}
