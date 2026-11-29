import { useQuery } from '@tanstack/react-query';
import { BarChart3, Cpu, ShieldAlert } from 'lucide-react';
import { modelsUsageApi } from '../api/modelsUsage';

export function UsagePage() {
  const { data: usage, isLoading: usageLoading } = useQuery({
    queryKey: ['usage'],
    queryFn: () => modelsUsageApi.getUsage(),
    staleTime: 0,
    refetchOnMount: 'always',
  });

  const { data: modelsData } = useQuery({
    queryKey: ['models'],
    queryFn: () => modelsUsageApi.getModels(),
  });

  if (usageLoading) {
    return <div className="p-6 text-sm text-zinc-500 dark:text-zinc-400">Loading usage &amp; quota details...</div>;
  }

  if (!usage) {
    return <div className="p-6 text-sm text-rose-600 dark:text-rose-400">Unable to load usage data.</div>;
  }

  const pct = usage.requests_limit > 0
    ? Math.min(100, Math.round((usage.requests_used / usage.requests_limit) * 100))
    : 0;
  const paidPct = usage.paid_budget_usd > 0
    ? Math.min(100, Math.round((usage.paid_spend_usd / usage.paid_budget_usd) * 100))
    : 0;

  return (
    <div className="h-full overflow-y-auto bg-zinc-50 p-6 dark:bg-zinc-950 lg:p-8">
      <div className="mx-auto max-w-5xl space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 dark:text-white">Usage &amp; Quotas</h1>
          <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
            {usage.actor_type === 'guest'
              ? 'Guest session usage (temporary free-tier quota).'
              : 'Registered account usage and spending limits.'}
          </p>
        </div>

        {/* Quota Summary Cards */}
        <div className="grid gap-4 md:grid-cols-3">
          <div className="rounded-2xl border border-zinc-200 bg-white p-4 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/70">
            <div className="flex items-center justify-between text-xs text-zinc-500 dark:text-zinc-400">
              <span>Free Requests Used</span>
              <BarChart3 className="h-4 w-4 text-indigo-500 dark:text-indigo-400" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-zinc-900 dark:text-white">
              {usage.requests_used} / {usage.requests_limit}
            </div>
            <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
              <div
                className={`h-full transition-all ${pct >= 100 ? 'bg-rose-500' : 'bg-indigo-500'}`}
                style={{ width: `${pct}%` }}
              />
            </div>
            <div className="mt-2 text-xs text-zinc-500 dark:text-zinc-400">
              {usage.requests_remaining} remaining
              {usage.reset_at && ` • Session expires ${new Date(usage.reset_at).toLocaleTimeString()}`}
            </div>
          </div>

          <div className="rounded-2xl border border-zinc-200 bg-white p-4 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/70">
            <div className="flex items-center justify-between text-xs text-zinc-500 dark:text-zinc-400">
              <span>Total Tokens Consumed</span>
              <Cpu className="h-4 w-4 text-emerald-500 dark:text-emerald-400" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-zinc-900 dark:text-white">
              {usage.total_tokens.toLocaleString()}
            </div>
            <div className="mt-2 text-xs text-zinc-500 dark:text-zinc-400">
              Across {usage.by_model.length} model(s)
            </div>
          </div>

          <div className="rounded-2xl border border-zinc-200 bg-white p-4 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/70">
            <div className="flex items-center justify-between text-xs text-zinc-500 dark:text-zinc-400">
              <span>Paid Model Spending</span>
              <ShieldAlert className="h-4 w-4 text-amber-500 dark:text-amber-400" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-zinc-900 dark:text-white">
              ${usage.paid_spend_usd.toFixed(4)}
              {usage.actor_type === 'user' && (
                <span className="text-sm font-normal text-zinc-500 dark:text-zinc-400">
                  {' '}
                  / ${usage.paid_budget_usd.toFixed(2)}
                </span>
              )}
            </div>
            {usage.actor_type === 'user' ? (
              <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
                <div
                  className={`h-full transition-all ${paidPct >= 100 ? 'bg-rose-500' : 'bg-amber-500'}`}
                  style={{ width: `${paidPct}%` }}
                />
              </div>
            ) : (
              <div className="mt-2 text-xs text-zinc-500 dark:text-zinc-400">
                Paid models are disabled for guest sessions.
              </div>
            )}
          </div>
        </div>

        {/* Available Models */}
        <div className="rounded-2xl border border-zinc-200 bg-white p-5 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/70">
          <h2 className="mb-3 text-sm font-semibold text-zinc-900 dark:text-zinc-100">Approved Models</h2>
          <div className="grid gap-3 md:grid-cols-3">
            {(modelsData?.models || []).map((m) => (
              <div
                key={m.id}
                className="rounded-xl border border-zinc-200 bg-zinc-50 p-3.5 text-xs dark:border-white/[0.06] dark:bg-zinc-950/70"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-zinc-900 dark:text-zinc-100">{m.display_name}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      m.is_free
                        ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300'
                        : 'bg-amber-100 text-amber-700 dark:bg-amber-500/20 dark:text-amber-300'
                    }`}
                  >
                    {m.is_free ? 'FREE' : m.category.toUpperCase()}
                  </span>
                </div>
                <p className="mt-1.5 text-zinc-600 dark:text-zinc-400">{m.description}</p>
                <div className="mt-2 text-[11px] text-zinc-500">
                  {m.eligible ? 'Available for your account' : 'Sign in required'}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Usage by Model */}
        <div className="rounded-2xl border border-zinc-200 bg-white p-5 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/70">
          <h2 className="mb-3 text-sm font-semibold text-zinc-900 dark:text-zinc-100">Usage by Model</h2>
          {usage.by_model.length === 0 ? (
            <p className="text-xs text-zinc-500 dark:text-zinc-400">No requests recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-zinc-200 text-zinc-500 dark:border-white/[0.06] dark:text-zinc-400">
                  <tr>
                    <th className="py-2 pr-4">Model</th>
                    <th className="py-2 pr-4">Tier</th>
                    <th className="py-2 pr-4">Requests</th>
                    <th className="py-2 pr-4">Tokens</th>
                    <th className="py-2">Est. Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-200 text-zinc-800 dark:divide-white/[0.06] dark:text-zinc-200">
                  {usage.by_model.map((row) => (
                    <tr key={row.model_id}>
                      <td className="py-2.5 pr-4 font-medium">{row.model_id}</td>
                      <td className="py-2.5 pr-4 uppercase">{row.pricing_tier}</td>
                      <td className="py-2.5 pr-4">{row.requests}</td>
                      <td className="py-2.5 pr-4">{row.total_tokens.toLocaleString()}</td>
                      <td className="py-2.5">${row.estimated_cost.toFixed(6)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* OpenRouter Account Info (if available) */}
        {usage.openrouter_account && (
          <div className="rounded-2xl border border-zinc-200 bg-white p-4 text-xs text-zinc-600 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/50 dark:text-zinc-400">
            <div className="font-semibold text-zinc-800 dark:text-zinc-200">
              OpenRouter Account-Wide Usage (Shared Platform API Key — Not Your Personal Quota)
            </div>
            <div className="mt-1 space-y-1">
              <div>
                Usage: ${Number(usage.openrouter_account.usage_usd ?? 0).toFixed(4)}
                {usage.openrouter_account.limit_usd !== null &&
                  ` / Limit: $${Number(usage.openrouter_account.limit_usd).toFixed(2)}`}
              </div>
              {usage.openrouter_account.free_daily_limit != null && (
                <div>
                  Free-tier daily quota: {usage.openrouter_account.free_daily_used ?? 0} /{' '}
                  {usage.openrouter_account.free_daily_limit} used (
                  {usage.openrouter_account.free_daily_remaining ?? 0} remaining today)
                </div>
              )}
            </div>
          </div>
        )}

        {/* Recent History */}
        <div className="rounded-2xl border border-zinc-200 bg-white p-5 shadow-xs dark:border-white/[0.08] dark:bg-zinc-900/70">
          <h2 className="mb-3 text-sm font-semibold text-zinc-900 dark:text-zinc-100">Recent Usage History</h2>
          {usage.history.length === 0 ? (
            <p className="text-xs text-zinc-500 dark:text-zinc-400">No usage history yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-zinc-200 text-zinc-500 dark:border-white/[0.06] dark:text-zinc-400">
                  <tr>
                    <th className="py-2 pr-3">Model</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Tokens</th>
                    <th className="py-2 pr-3">Cost</th>
                    <th className="py-2">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-200 text-zinc-700 dark:divide-white/[0.06] dark:text-zinc-300">
                  {usage.history.map((h) => (
                    <tr key={h.id}>
                      <td className="py-2.5 pr-3">{h.model_id}</td>
                      <td className="py-2.5 pr-3">
                        <span
                          className={
                            h.status === 'success' ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
                          }
                        >
                          {h.status}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3">{h.total_tokens}</td>
                      <td className="py-2.5 pr-3">
                        ${h.estimated_cost.toFixed(6)} ({h.cost_source})
                      </td>
                      <td className="py-2.5">{new Date(h.created_at).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
