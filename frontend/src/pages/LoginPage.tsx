import { FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { extractErrorMessage } from '../api/client';
import { BrandLogo } from '../components/BrandLogo';
import { useAuth } from '../contexts/AuthContext';

export function LoginPage() {
  const { login, startGuest, sessionExpiredMessage, clearExpiredMessage } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    clearExpiredMessage();
    setSubmitting(true);
    try {
      await login(email, password);
      navigate('/chat');
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleGuest = async () => {
    setError(null);
    clearExpiredMessage();
    setSubmitting(true);
    try {
      await startGuest();
      navigate('/chat');
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="ambient-mesh flex min-h-screen items-center justify-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <div className="w-full max-w-md rounded-3xl border border-zinc-200 bg-white/95 p-8 shadow-xl backdrop-blur-xl dark:border-white/[0.1] dark:bg-zinc-900/90 dark:shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <BrandLogo size={40} />
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-white">Sign in to MINERVA</h1>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">Multi-Domain RAG Knowledge System</p>
          </div>
        </div>

        {(sessionExpiredMessage || error) && (
          <div
            role="alert"
            className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300"
          >
            {error || sessionExpiredMessage}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <div>
            <label htmlFor="email" className="mb-1 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
              Email
            </label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-sm text-zinc-900 placeholder-zinc-400 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-950 dark:text-zinc-100 dark:placeholder-zinc-500"
              placeholder="you@example.com"
            />
          </div>

          <div>
            <label htmlFor="password" className="mb-1 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
              Password
            </label>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-sm text-zinc-900 placeholder-zinc-400 focus:border-indigo-500 focus:outline-none dark:border-white/[0.08] dark:bg-zinc-950 dark:text-zinc-100 dark:placeholder-zinc-500"
              placeholder="••••••••"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-indigo-600 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            {submitting ? 'Signing in...' : 'Sign In'}
          </button>
        </form>

        <div className="my-5 flex items-center gap-3 text-xs text-zinc-400 dark:text-zinc-500">
          <div className="h-px flex-1 bg-zinc-200 dark:bg-white/[0.08]" />
          <span>or</span>
          <div className="h-px flex-1 bg-zinc-200 dark:bg-white/[0.08]" />
        </div>

        <button
          type="button"
          onClick={() => void handleGuest()}
          disabled={submitting}
          className="w-full rounded-xl border border-zinc-200 bg-zinc-100 py-2.5 text-sm font-medium text-zinc-800 transition hover:bg-zinc-200/70 dark:border-white/[0.08] dark:bg-zinc-800/60 dark:text-zinc-200 dark:hover:bg-zinc-800 disabled:opacity-50"
        >
          Continue as Guest
        </button>

        <p className="mt-6 text-center text-xs text-zinc-500 dark:text-zinc-400">
          Don&apos;t have an account?{' '}
          <Link to="/register" className="text-indigo-400 hover:underline">
            Create one
          </Link>
        </p>
      </div>
    </div>
  );
}
