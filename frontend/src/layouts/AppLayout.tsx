import { useState } from 'react';
import { Link, Outlet } from 'react-router-dom';
import { Menu, PanelLeftClose, PanelLeftOpen, Sparkles, User as UserIcon } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { useAuth } from '../contexts/AuthContext';

export function AppLayout() {
  const { user, isGuest } = useAuth();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  return (
    <div className="flex h-screen overflow-hidden bg-zinc-950 text-zinc-100">
      <Sidebar
        isOpen={drawerOpen}
        collapsed={collapsed}
        onClose={() => setDrawerOpen(false)}
      />

      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex h-12 shrink-0 items-center justify-between border-b border-white/[0.06] bg-zinc-950/80 px-3 backdrop-blur-md lg:px-5">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation"
              className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-zinc-800/70 hover:text-zinc-100 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label="Toggle sidebar"
              title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="hidden rounded-lg p-1.5 text-zinc-400 transition hover:bg-zinc-800/70 hover:text-zinc-100 lg:inline-flex"
            >
              {collapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>
            <Link to="/chat" className="flex items-center gap-2 text-sm font-semibold tracking-tight text-zinc-100">
              <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 via-violet-500 to-rose-500 text-white shadow-sm">
                <Sparkles className="h-3.5 w-3.5" />
              </span>
              <span>DevDocs RAG</span>
            </Link>
          </div>

          <div className="flex items-center gap-2">
            {user ? (
              <Link
                to="/profile"
                className="flex items-center gap-2 rounded-full border border-white/[0.08] bg-zinc-900/80 px-2.5 py-1 text-xs text-zinc-300 transition hover:border-white/[0.16] hover:text-white"
              >
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-500/20 text-[10px] font-semibold text-indigo-300">
                  {(user.full_name || user.email).slice(0, 1).toUpperCase()}
                </span>
                <span className="hidden max-w-[140px] truncate sm:inline">
                  {user.full_name || user.email}
                </span>
              </Link>
            ) : (
              <div className="flex items-center gap-1.5">
                {isGuest && (
                  <span className="hidden items-center gap-1 rounded-full border border-white/[0.08] bg-zinc-900/70 px-2.5 py-1 text-[11px] text-zinc-400 sm:inline-flex">
                    <UserIcon className="h-3 w-3 text-zinc-500" />
                    Guest
                  </span>
                )}
                <Link
                  to="/login"
                  className="rounded-full border border-white/[0.08] bg-zinc-900/80 px-3 py-1 text-xs font-medium text-zinc-200 transition hover:bg-zinc-800"
                >
                  Sign In
                </Link>
              </div>
            )}
          </div>
        </header>

        <main className="flex-1 overflow-hidden">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
