import { useEffect, useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, Menu, PanelLeftClose, PanelLeftOpen, User as UserIcon } from 'lucide-react';
import { BrandLogo } from '../components/BrandLogo';
import { Sidebar } from '../components/Sidebar';
import { useAuth } from '../contexts/AuthContext';

export function AppLayout() {
  const { user, isGuest } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  const isChatRoute = location.pathname === '/chat' || location.pathname.startsWith('/chat/');

  useEffect(() => {
    if (isChatRoute) {
      sessionStorage.setItem('last_chat_path', location.pathname);
    }
  }, [isChatRoute, location.pathname]);

  const lastChatPath = sessionStorage.getItem('last_chat_path') || '/chat';

  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1);
    } else {
      navigate(lastChatPath);
    }
  };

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
            <Link
              to={lastChatPath}
              className="flex items-center gap-2 text-sm font-semibold tracking-tight text-zinc-100"
            >
              <BrandLogo size={24} />
              <span>DevDocs RAG</span>
            </Link>
            {!isChatRoute && (
              <button
                type="button"
                onClick={handleBack}
                aria-label="Go back"
                className="ml-2 inline-flex items-center gap-1 rounded-full border border-white/[0.08] bg-zinc-900/80 px-2.5 py-1 text-xs font-medium text-zinc-300 transition hover:border-white/[0.16] hover:text-white"
              >
                <ArrowLeft className="h-3 w-3" />
                Back
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            {user ? (
              <Link
                to="/profile"
                className="flex items-center gap-2 rounded-full border border-white/[0.08] bg-zinc-900/80 px-2.5 py-1 text-xs text-zinc-300 transition hover:border-white/[0.16] hover:text-white"
              >
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-zinc-800 text-[10px] font-semibold text-zinc-200">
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
