import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  Activity,
  AlertTriangle,
  Building2,
  Cpu,
  Play,
  RefreshCw,
  ShieldCheck,
  Ticket,
  Users,
} from 'lucide-react';
import { SkeletonCard } from '../components/SkeletonCard';
import {
  ApiError,
  createAdminInvite,
  getAdminAudit,
  getAdminCompanies,
  getAdminInfra,
  getAdminInvites,
  getAdminLlmUsage,
  getAdminOverview,
  getAdminRunEvents,
  getAdminRuns,
  getAdminSources,
  getAdminSuggestions,
  getAdminUsers,
  importAdminCompaniesCsv,
  probeAdminSource,
  redetectAdminCompany,
  reviewAdminSuggestion,
  revokeAdminInvite,
  toggleAdminSource,
  triggerAdminPipelineRun,
  updateAdminUserStatus,
} from '../lib/api';

type AdminTab = 'overview' | 'users' | 'invites' | 'sources' | 'pipeline' | 'infra' | 'audit';

const TABS: Array<{ id: AdminTab; label: string }> = [
  { id: 'overview', label: 'Overview' },
  { id: 'users', label: 'Users' },
  { id: 'invites', label: 'Invites' },
  { id: 'sources', label: 'Sources & Companies' },
  { id: 'pipeline', label: 'Pipeline' },
  { id: 'infra', label: 'LLM & Infra' },
  { id: 'audit', label: 'Audit Log' },
];

function errText(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function AdminPage() {
  const [tab, setTab] = useState<AdminTab>('overview');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [overview, setOverview] = useState<Record<string, unknown> | null>(null);
  const [users, setUsers] = useState<Array<Record<string, unknown>>>([]);
  const [invites, setInvites] = useState<Array<Record<string, unknown>>>([]);
  const [sources, setSources] = useState<Array<Record<string, unknown>>>([]);
  const [brokenCompanies, setBrokenCompanies] = useState<Array<Record<string, unknown>>>([]);
  const [suggestions, setSuggestions] = useState<Array<Record<string, unknown>>>([]);
  const [runs, setRuns] = useState<Array<Record<string, unknown>>>([]);
  const [ghMinutes, setGhMinutes] = useState(0);
  const [runEvents, setRunEvents] = useState<Array<Record<string, unknown>>>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [llmUsage, setLlmUsage] = useState<Record<string, unknown> | null>(null);
  const [infra, setInfra] = useState<Record<string, unknown> | null>(null);
  const [auditItems, setAuditItems] = useState<Array<Record<string, unknown>>>([]);

  const [inviteMaxUses, setInviteMaxUses] = useState(5);
  const [inviteNote, setInviteNote] = useState('');
  const [csvText, setCsvText] = useState('');

  const loadTab = useCallback(async (targetTab: AdminTab) => {
    setLoading(true);
    setError(null);
    try {
      if (targetTab === 'overview') {
        setOverview(await getAdminOverview());
      } else if (targetTab === 'users') {
        const res = await getAdminUsers();
        setUsers(res.items);
      } else if (targetTab === 'invites') {
        const res = await getAdminInvites();
        setInvites(res.items);
      } else if (targetTab === 'sources') {
        const [sRes, cRes, sugRes] = await Promise.all([
          getAdminSources(),
          getAdminCompanies('broken'),
          getAdminSuggestions(),
        ]);
        setSources(sRes.items);
        setBrokenCompanies(cRes.items);
        setSuggestions(sugRes.items);
      } else if (targetTab === 'pipeline') {
        const res = await getAdminRuns();
        setRuns(res.items);
        setGhMinutes(res.gh_minutes_this_month);
      } else if (targetTab === 'infra') {
        const [llmRes, infraRes] = await Promise.all([getAdminLlmUsage(), getAdminInfra()]);
        setLlmUsage(llmRes);
        setInfra(infraRes);
      } else if (targetTab === 'audit') {
        const res = await getAdminAudit();
        setAuditItems(res.items);
      }
    } catch (err) {
      setError(errText(err, 'Failed to load admin data.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadTab(tab);
  }, [tab, loadTab]);

  const handleCreateInvite = async (e: FormEvent) => {
    e.preventDefault();
    setNotice(null);
    try {
      const created = await createAdminInvite({
        max_uses: inviteMaxUses,
        expires_in_days: 14,
        note: inviteNote.trim() || undefined,
      });
      setInviteNote('');
      setNotice(`Created invite code: ${String(created.code)}`);
      await loadTab('invites');
    } catch (err) {
      setError(errText(err, 'Failed to create invite.'));
    }
  };

  const handleImportCsv = async (e: FormEvent) => {
    e.preventDefault();
    if (!csvText.trim()) return;
    setNotice(null);
    try {
      const stats = await importAdminCompaniesCsv(csvText, false);
      setCsvText('');
      setNotice(`Imported ${stats.imported ?? 0} companies (skipped ${stats.skipped_duplicate ?? 0} duplicates).`);
      await loadTab('sources');
    } catch (err) {
      setError(errText(err, 'CSV import failed.'));
    }
  };

  const handleViewEvents = async (runId: string) => {
    try {
      const res = await getAdminRunEvents(runId);
      setSelectedRunId(runId);
      setRunEvents(res.items);
    } catch (err) {
      setError(errText(err, 'Failed to load run events.'));
    }
  };

  const alerts = (overview?.active_alerts as Array<Record<string, unknown>> | undefined) ?? [];

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">Admin Console</h1>
          <p className="text-[13px] text-[#4a6080]">
            Beta telemetry, invites, source health, pipeline runs, and infrastructure alerts.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadTab(tab)}
          className="btn-secondary inline-flex items-center gap-1.5 text-[12px]"
        >
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
          Refresh
        </button>
      </header>

      <nav aria-label="Admin sections" className="flex flex-wrap gap-1.5 border-b border-[#d4dde8] pb-3">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-3 py-1.5 rounded-lg text-[12.5px] font-semibold cursor-pointer ${
              tab === t.id
                ? 'bg-[#136299] text-[#ffffff]'
                : 'bg-[#ffffff] border border-[#d4dde8] text-[#4a6080] hover:border-[#136299]'
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {error && (
        <div role="alert" className="bg-[#ffdad6]/70 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="bg-[#e6f7f4] border border-[#b7e4dc] text-[#006b5c] rounded-xl p-3 text-[13px]">
          {notice}
        </div>
      )}

      {loading ? (
        <SkeletonCard variant="panel" count={2} />
      ) : (
        <>
          {tab === 'overview' && overview && (
            <div className="space-y-4">
              {alerts.length > 0 && (
                <div className="bg-[#fff3e0] border border-[#f3d1a5] rounded-2xl p-4 space-y-2">
                  <div className="flex items-center gap-2 font-bold text-[13.5px] text-[#9a5b13]">
                    <AlertTriangle className="w-4 h-4" aria-hidden="true" />
                    Active Watchdog Alerts ({alerts.length})
                  </div>
                  <ul className="space-y-1 text-[12.5px] text-[#7c480d]">
                    {alerts.map((a, idx) => (
                      <li key={idx}>
                        <strong>{String(a.title)}:</strong> {String(a.detail)}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {[
                  { label: 'Total Signups', value: overview.signups_total },
                  { label: 'Active Users', value: overview.active_users },
                  { label: 'DAU / WAU', value: `${String(overview.dau)} / ${String(overview.wau)}` },
                  { label: 'Onboarding %', value: `${String(overview.onboarding_completion_pct)}%` },
                  { label: 'Matches Viewed', value: overview.matches_viewed },
                  { label: 'Saved / Applied', value: `${String(overview.matches_saved)} / ${String(overview.matches_applied)}` },
                  { label: 'Digest Clicks', value: overview.digest_clicks },
                  { label: 'Pipeline Error %', value: `${String(overview.error_rate_pct)}%` },
                ].map((kpi) => (
                  <div key={kpi.label} className="bg-[#ffffff] border border-[#d4dde8] rounded-xl p-4 shadow-sm">
                    <div className="text-[11.5px] text-[#4a6080] font-semibold">{kpi.label}</div>
                    <div className="text-[20px] font-bold text-[#0f1c2b] mt-1">{String(kpi.value ?? 0)}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === 'users' && (
            <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-3 overflow-x-auto">
              <div className="flex items-center gap-2 font-bold text-[15px]">
                <Users className="w-4 h-4 text-[#136299]" aria-hidden="true" />
                Users ({users.length})
              </div>
              <table className="w-full text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-[#eef2f7] text-[#4a6080]">
                    <th className="py-2 pr-3">Email</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Step</th>
                    <th className="py-2 pr-3">AI Today</th>
                    <th className="py-2">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef2f7]">
                  {users.map((u) => (
                    <tr key={String(u.id)}>
                      <td className="py-2.5 pr-3 font-medium">{String(u.email)}</td>
                      <td className="py-2.5 pr-3">{String(u.status)}</td>
                      <td className="py-2.5 pr-3">{String(u.onboarding_step)}/8</td>
                      <td className="py-2.5 pr-3">{String(u.reviews_used_today)}</td>
                      <td className="py-2.5 flex gap-1.5">
                        {u.status !== 'active' && (
                          <button
                            type="button"
                            onClick={() => void updateAdminUserStatus(String(u.id), 'active').then(() => loadTab('users'))}
                            className="text-[11.5px] font-semibold text-[#006b5c] hover:underline cursor-pointer"
                          >
                            Restore
                          </button>
                        )}
                        {u.status === 'active' && (
                          <button
                            type="button"
                            onClick={() => void updateAdminUserStatus(String(u.id), 'paused').then(() => loadTab('users'))}
                            className="text-[11.5px] font-semibold text-[#9a5b13] hover:underline cursor-pointer"
                          >
                            Pause
                          </button>
                        )}
                        {u.status !== 'banned' && (
                          <button
                            type="button"
                            onClick={() => void updateAdminUserStatus(String(u.id), 'banned').then(() => loadTab('users'))}
                            className="text-[11.5px] font-semibold text-[#ba1a1a] hover:underline cursor-pointer"
                          >
                            Ban
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {tab === 'invites' && (
            <div className="space-y-4">
              <form onSubmit={handleCreateInvite} className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm flex flex-wrap items-end gap-3">
                <div>
                  <label className="block text-[12px] font-bold text-[#0f1c2b] mb-1">Max uses</label>
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={inviteMaxUses}
                    onChange={(e) => setInviteMaxUses(Number(e.target.value) || 1)}
                    className="w-24 px-3 py-1.5 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px]"
                  />
                </div>
                <div className="flex-1 min-w-[200px]">
                  <label className="block text-[12px] font-bold text-[#0f1c2b] mb-1">Note</label>
                  <input
                    type="text"
                    value={inviteNote}
                    onChange={(e) => setInviteNote(e.target.value)}
                    placeholder="Wave 1 batch-mates"
                    className="w-full px-3 py-1.5 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px]"
                  />
                </div>
                <button type="submit" className="btn-primary inline-flex items-center gap-1.5">
                  <Ticket className="w-4 h-4" aria-hidden="true" />
                  Generate invite
                </button>
              </form>

              <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-2">
                {invites.map((inv) => (
                  <div key={String(inv.id)} className="flex flex-wrap items-center justify-between gap-2 py-2 border-b border-[#eef2f7] last:border-0 text-[12.5px]">
                    <div>
                      <span className="font-mono font-bold text-[#136299]">{String(inv.code)}</span>
                      <span className="text-[#4a6080] ml-2">
                        {String(inv.used_count)}/{String(inv.max_uses)} used
                      </span>
                      {Boolean(inv.note) && <span className="text-[#4a6080] ml-2">· {String(inv.note)}</span>}
                    </div>
                    {!inv.revoked ? (
                      <button
                        type="button"
                        onClick={() => void revokeAdminInvite(String(inv.id)).then(() => loadTab('invites'))}
                        className="text-[11.5px] font-semibold text-[#ba1a1a] hover:underline cursor-pointer"
                      >
                        Revoke
                      </button>
                    ) : (
                      <span className="text-[11px] text-[#ba1a1a] font-semibold">Revoked</span>
                    )}
                  </div>
                ))}
              </section>
            </div>
          )}

          {tab === 'sources' && (
            <div className="space-y-4">
              <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-3">
                <h2 className="text-[15px] font-bold">Sources Health</h2>
                {sources.map((s) => (
                  <div key={String(s.key)} className="flex flex-wrap items-center justify-between gap-2 py-2 border-b border-[#eef2f7] last:border-0 text-[12.5px]">
                    <div>
                      <strong>{String(s.display_name)}</strong> ({String(s.status)}) · yield {String(s.avg_yield)}
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => void toggleAdminSource(String(s.key), !s.globally_enabled).then(() => loadTab('sources'))}
                        className="btn-secondary text-[11.5px] py-1 px-2.5"
                      >
                        {s.globally_enabled ? 'Disable' : 'Enable'}
                      </button>
                      <button
                        type="button"
                        onClick={() => void probeAdminSource(String(s.key)).then(() => loadTab('sources'))}
                        className="btn-secondary text-[11.5px] py-1 px-2.5"
                      >
                        Probe
                      </button>
                    </div>
                  </div>
                ))}
              </section>

              <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-3">
                <div className="flex items-center gap-2 font-bold text-[15px]">
                  <Building2 className="w-4 h-4 text-[#136299]" aria-hidden="true" />
                  Broken Companies ({brokenCompanies.length}) &amp; Suggestions ({suggestions.length})
                </div>
                {brokenCompanies.map((c) => (
                  <div key={String(c.id)} className="flex items-center justify-between py-1.5 text-[12.5px]">
                    <span>{String(c.name)} ({String(c.ats_type ?? 'unknown')})</span>
                    <button
                      type="button"
                      onClick={() => void redetectAdminCompany(String(c.id)).then(() => loadTab('sources'))}
                      className="text-[11.5px] font-semibold text-[#136299] hover:underline cursor-pointer"
                    >
                      Re-detect
                    </button>
                  </div>
                ))}
                {suggestions
                  .filter((sug) => sug.status === 'open')
                  .map((sug) => (
                    <div key={String(sug.id)} className="flex items-center justify-between py-1.5 text-[12.5px] border-t border-[#eef2f7]">
                      <span>Suggestion: {String(sug.name_or_url)}</span>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => void reviewAdminSuggestion(String(sug.id), 'approve').then(() => loadTab('sources'))}
                          className="text-[11.5px] font-semibold text-[#006b5c] hover:underline cursor-pointer"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => void reviewAdminSuggestion(String(sug.id), 'reject').then(() => loadTab('sources'))}
                          className="text-[11.5px] font-semibold text-[#ba1a1a] hover:underline cursor-pointer"
                        >
                          Reject
                        </button>
                      </div>
                    </div>
                  ))}

                <form onSubmit={handleImportCsv} className="space-y-2 pt-2 border-t border-[#eef2f7]">
                  <label className="block text-[12px] font-bold">Import Company Seed CSV</label>
                  <textarea
                    rows={3}
                    value={csvText}
                    onChange={(e) => setCsvText(e.target.value)}
                    placeholder="name,careers_url,region,industry"
                    className="w-full p-2.5 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[12px] font-mono"
                  />
                  <button type="submit" className="btn-primary text-[12px]">
                    Import CSV
                  </button>
                </form>
              </section>
            </div>
          )}

          {tab === 'pipeline' && (
            <div className="space-y-4">
              <div className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-[13.5px] font-bold">
                  <Activity className="w-4 h-4 text-[#136299]" aria-hidden="true" />
                  GH Actions minutes this month: {ghMinutes} min
                </div>
                <button
                  type="button"
                  onClick={() =>
                    void triggerAdminPipelineRun()
                      .then(() => setNotice('Pipeline workflow dispatch requested.'))
                      .catch((e) => setError(errText(e, 'Dispatch failed.')))
                  }
                  className="btn-primary inline-flex items-center gap-1.5 text-[12.5px]"
                >
                  <Play className="w-3.5 h-3.5" aria-hidden="true" />
                  Run now
                </button>
              </div>
              <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-2">
                {runs.map((r) => (
                  <div key={String(r.id)} className="flex flex-wrap items-center justify-between gap-2 py-2 border-b border-[#eef2f7] last:border-0 text-[12.5px]">
                    <div>
                      <strong>{String(r.status)}</strong> · {String(r.trigger)} · stage {String(r.stage)}
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleViewEvents(String(r.id))}
                      className="text-[11.5px] font-semibold text-[#136299] hover:underline cursor-pointer"
                    >
                      View events
                    </button>
                  </div>
                ))}
              </section>
              {selectedRunId && (
                <section className="bg-[#0f1c2b] text-[#eef2f7] rounded-2xl p-4 font-mono text-[11.5px] space-y-1 max-h-64 overflow-y-auto">
                  <div className="text-[#5b9bd5] font-bold">Events for {selectedRunId}</div>
                  {runEvents.map((ev) => (
                    <div key={String(ev.id)}>
                      [{String(ev.level)}] [{String(ev.stage)}] {String(ev.message)}
                    </div>
                  ))}
                </section>
              )}
            </div>
          )}

          {tab === 'infra' && llmUsage && infra && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-2 text-[13px]">
                <div className="flex items-center gap-2 font-bold text-[15px]">
                  <Cpu className="w-4 h-4 text-[#136299]" aria-hidden="true" />
                  LLM Usage Today
                </div>
                <p>
                  Shared tokens: {String(llmUsage.shared_tokens_used_today)} / {String(llmUsage.shared_token_limit)} (
                  {String(llmUsage.shared_budget_pct)}%)
                </p>
              </section>
              <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-2 text-[13px]">
                <div className="flex items-center gap-2 font-bold text-[15px]">
                  <ShieldCheck className="w-4 h-4 text-[#136299]" aria-hidden="true" />
                  Infra Health
                </div>
                <p>
                  DB Size: {infra.db_size_mb !== null ? `${String(infra.db_size_mb)} MB / 500 MB` : 'SQLite (local)'}
                </p>
                <p>
                  Hours since last success:{' '}
                  {infra.hours_since_last_success !== null ? `${String(infra.hours_since_last_success)}h` : 'N/A'}
                </p>
                <p>
                  Emails sent / failed: {String(infra.emails_sent_total)} / {String(infra.emails_failed_total)}
                </p>
              </section>
            </div>
          )}

          {tab === 'audit' && (
            <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-2">
              {auditItems.map((a) => (
                <div key={String(a.id)} className="py-2 border-b border-[#eef2f7] last:border-0 text-[12.5px]">
                  <span className="font-mono font-bold text-[#136299]">{String(a.action)}</span> →{' '}
                  <span>{String(a.target ?? '')}</span>
                </div>
              ))}
            </section>
          )}
        </>
      )}
    </div>
  );
}
