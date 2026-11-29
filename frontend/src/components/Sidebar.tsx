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
  Trash2,
  X,
} from 'lucide-react';
import { BrandLogo } from './BrandLogo';
import { chatApi } from '../api/chat';
import { useAuth } from '../contexts/AuthContext';

interface SidebarProps {
  isOpen: boolean;
  collapsed?: boolean;
  onClose: () => void;
}

export function Sidebar({ isOpen, collapsed = false, onClose }: SidebarProps) {
  const { user, isGuest, logout, startGuest } = useAuth();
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
    const wasGuest = isGuest;
    await logout();
    if (wasGuest) {
      try {
        await startGuest();
      } catch {
        // Keep Guest Mode route open even if guest session creation needs retry
      }
      navigate('/chat', { replace: true });
      return;
    }
    navigate('/login');
  };

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/70 backdrop-blur-xs lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex flex-col border-r border-zinc-200 bg-zinc-50/95 backdrop-blur-xl transition-all duration-200 dark:border-white/[0.06] dark:bg-zinc-900/95 lg:static ${
          isOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        } ${collapsed ? 'lg:w-0 lg:overflow-hidden lg:border-r-0' : 'w-68'}`}
      >
        {/* Mobile Header */}
        <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-3 dark:border-white/[0.06] lg:hidden">
          <Link to="/chat" className="flex items-center gap-2.5" onClick={onClose}>
            <BrandLogo size={26} />
            <span className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">MINERVA</span>
          </Link>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="rounded-lg p-1 text-zinc-500 hover:bg-zinc-200/70 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* New Conversation */}
        <div className="p-3">
          <button
            type="button"
            onClick={() => createMutation.mutate()}
            disabled={createMutation.isPending}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-zinc-200 bg-white px-3 py-2 text-xs font-medium text-zinc-900 shadow-xs transition hover:border-zinc-300 hover:bg-zinc-100 dark:border-white/[0.1] dark:bg-zinc-800/80 dark:text-zinc-100 dark:hover:border-white/[0.18] dark:hover:bg-zinc-800 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5 text-indigo-500 dark:text-indigo-400" />
            New Conversation
          </button>
        </div>

        {/* Search */}
        <div className="px-3 pb-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-zinc-400 dark:text-zinc-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search conversations..."
              aria-label="Search conversations"
              className="w-full rounded-xl border border-zinc-200 bg-white py-1.5 pl-8 pr-3 text-xs text-zinc-900 placeholder-zinc-400 transition focus:border-indigo-500/60 focus:outline-none dark:border-white/[0.06] dark:bg-zinc-950/70 dark:text-zinc-200 dark:placeholder-zinc-500"
            />
          </div>
        </div>

        {/* Conversation History */}
        <div className="flex-1 overflow-y-auto px-2 py-1">
          <div className="px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            Recent Chats
          </div>
          {isLoading ? (
            <div className="px-2.5 py-3 text-xs text-zinc-500">Loading conversations...</div>
          ) : conversations.length === 0 ? (
            <div className="px-2.5 py-3 text-xs text-zinc-500">No conversations yet.</div>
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
                          className="w-full rounded-lg border border-indigo-500 bg-zinc-950 px-2 py-1 text-xs text-zinc-100 focus:outline-none"
                        />
                        <button
                          type="submit"
                          aria-label="Save title"
                          className="rounded-lg p-1 text-emerald-400 hover:bg-zinc-800"
                        >
                          <Check className="h-3.5 w-3.5" />
                        </button>
                      </form>
                    ) : (
                      <>
                        <Link
                          to={`/chat/${conv.id}`}
                          onClick={onClose}
                          className={`flex flex-1 items-center gap-2 truncate rounded-xl px-2.5 py-2 text-xs transition ${
                            active
                              ? 'bg-zinc-200/80 font-medium text-zinc-950 dark:bg-zinc-800/90 dark:text-white'
                              : 'text-zinc-600 hover:bg-zinc-200/50 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800/50 dark:hover:text-zinc-200'
                          }`}
                        >
                          <MessageSquare
                            className={`h-3.5 w-3.5 shrink-0 ${
                              active ? 'text-indigo-500 dark:text-indigo-400' : 'text-zinc-400 dark:text-zinc-500'
                            }`}
                          />
                          <span className="truncate">{conv.title}</span>
                        </Link>
                        <button
                          type="button"
                          aria-label={`Rename ${conv.title}`}
                          onClick={() => {
                            setEditingId(conv.id);
                            setEditTitle(conv.title);
                          }}
                          className="hidden rounded-lg p-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100 group-hover:block"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${conv.title}`}
                          onClick={() => deleteMutation.mutate(conv.id)}
                          className="hidden rounded-lg p-1 text-zinc-500 hover:bg-zinc-200 hover:text-rose-600 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-rose-400 group-hover:block"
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
        <div className="space-y-0.5 border-t border-zinc-200 p-2 dark:border-white/[0.06]">
          <Link
            to="/documents"
            onClick={onClose}
            className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
              location.pathname === '/documents'
                ? 'bg-zinc-200/80 text-zinc-950 dark:bg-zinc-800/90 dark:text-white'
                : 'text-zinc-600 hover:bg-zinc-200/50 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800/50 dark:hover:text-zinc-200'
            }`}
          >
            <FileText className="h-4 w-4 text-zinc-500 dark:text-zinc-400" />
            Document Library
          </Link>

          <Link
            to="/usage"
            onClick={onClose}
            className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
              location.pathname === '/usage'
                ? 'bg-zinc-200/80 text-zinc-950 dark:bg-zinc-800/90 dark:text-white'
                : 'text-zinc-600 hover:bg-zinc-200/50 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800/50 dark:hover:text-zinc-200'
            }`}
          >
            <BarChart3 className="h-4 w-4 text-zinc-500 dark:text-zinc-400" />
            Usage &amp; Quotas
          </Link>

          {user ? (
            <Link
              to="/profile"
              onClick={onClose}
              className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
                location.pathname === '/profile'
                  ? 'bg-zinc-200/80 text-zinc-950 dark:bg-zinc-800/90 dark:text-white'
                  : 'text-zinc-600 hover:bg-zinc-200/50 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800/50 dark:hover:text-zinc-200'
              }`}
            >
              <Settings className="h-4 w-4 text-zinc-500 dark:text-zinc-400" />
              <span className="truncate">{user.full_name || user.email}</span>
            </Link>
          ) : (
            <div className="flex gap-1.5 px-1 py-1.5">
              <Link
                to="/login"
                onClick={onClose}
                className="flex-1 rounded-xl border border-zinc-200 bg-white py-1.5 text-center text-xs font-medium text-zinc-800 transition hover:bg-zinc-100 dark:border-white/[0.08] dark:bg-transparent dark:text-zinc-200 dark:hover:bg-zinc-800"
              >
                Sign In
              </Link>
              <Link
                to="/register"
                onClick={onClose}
                className="flex-1 rounded-xl bg-indigo-50 py-1.5 text-center text-xs font-medium text-indigo-700 transition hover:bg-indigo-100 dark:bg-indigo-500/20 dark:text-indigo-300 dark:hover:bg-indigo-500/30"
              >
                Register
              </Link>
            </div>
          )}

          <button
            type="button"
            onClick={() => void handleLogout()}
            className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium text-zinc-600 transition hover:bg-zinc-200/50 hover:text-rose-600 dark:text-zinc-400 dark:hover:bg-zinc-800/50 dark:hover:text-rose-300"
          >
            <LogOut className="h-4 w-4" />
            {isGuest ? 'End Guest Session' : 'Logout'}
          </button>
        </div>
      </aside>
    </>
  );
}
