"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Database,
  Eye,
  Filter,
  Info,
  Loader2,
  Mail,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Smartphone,
  X,
} from "lucide-react";
import { apiClient, ApiError } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";

type OutboxStatus = "PENDING" | "PROCESSING" | "SENT" | "FAILED" | "DEAD_LETTER";
type OutboxChannel = "EMAIL" | "PUSH";

interface OutboxJobItem {
  id: string;
  channel: OutboxChannel | string;
  recipient: string;
  template_name: string;
  payload: Record<string, unknown>;
  status: OutboxStatus | string;
  attempts: number;
  max_retries: number;
  last_error: string | null;
  idempotency_key: string;
  scheduled_at: string;
  locked_at: string | null;
  worker_id: string | null;
  sent_at: string | null;
  created_at: string;
}

interface OutboxJobListResponse {
  items: OutboxJobItem[];
  total: number;
  page: number;
  limit: number;
  total_pages: number;
}

interface OutboxRetryResponse {
  job_id: string;
  status: string;
  message: string;
}

interface HealthResponse {
  status: "healthy" | "degraded" | "unhealthy" | string;
  version: string;
  environment: string;
  timestamp: string;
  database: {
    connected: boolean;
    dialect: string;
    latency_ms: number;
    error: string | null;
  };
}

interface OutboxSummaryCounts {
  pending: number;
  processing: number;
  sent: number;
  failed: number;
  deadLetter: number;
  email: number;
  push: number;
}

const SENSITIVE_KEY_PATTERN = /(otp|token|password|secret|code|reset|magic|auth|key|pin)/i;

export function maskRecipient(recipient: string, channel: string): string {
  if (!recipient) return "—";
  if (channel === "EMAIL" || recipient.includes("@")) {
    const [local, domain] = recipient.split("@");
    if (!domain) return `${recipient.slice(0, 2)}***`;
    const visible = local.length > 2 ? local.slice(0, 2) : local.slice(0, 1);
    return `${visible}***@${domain}`;
  }
  // Push device token or identifier
  if (recipient.length <= 10) return `${recipient.slice(0, 3)}***`;
  return `${recipient.slice(0, 6)}…${recipient.slice(-4)}`;
}

export function sanitizePayload(payload: Record<string, unknown>): Record<string, unknown> {
  const sanitized: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(payload || {})) {
    if (SENSITIVE_KEY_PATTERN.test(k)) {
      sanitized[k] = "***REDACTED***";
    } else if (v && typeof v === "object" && !Array.isArray(v)) {
      sanitized[k] = sanitizePayload(v as Record<string, unknown>);
    } else {
      sanitized[k] = v;
    }
  }
  return sanitized;
}

function isPermanentFcmError(job: OutboxJobItem): boolean {
  return Boolean(job.last_error && job.last_error.includes("[Permanent FCM token error]"));
}

function isRetryable(job: OutboxJobItem): boolean {
  return (job.status === "FAILED" || job.status === "DEAD_LETTER") && !isPermanentFcmError(job);
}

const STATUS_BADGE_STYLES: Record<string, string> = {
  PENDING: "bg-amber-50 text-amber-800 border-amber-200",
  PROCESSING: "bg-blue-50 text-blue-800 border-blue-200",
  SENT: "bg-emerald-50 text-emerald-800 border-emerald-200",
  FAILED: "bg-rose-50 text-rose-800 border-rose-200",
  DEAD_LETTER: "bg-red-100 text-red-900 border-red-300",
};

export default function AdminOperationsPage() {
  const { user, isLoading: authLoading } = useAuth();
  const isAdmin = user?.role === "ADMIN" || user?.role === "SUPER_ADMIN";
  const isSuperAdmin = user?.role === "SUPER_ADMIN";

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [summary, setSummary] = useState<OutboxSummaryCounts | null>(null);

  const [jobs, setJobs] = useState<OutboxJobItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [limit] = useState(20);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<"ALL_JOBS" | "DEAD_LETTER">("ALL_JOBS");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [channelFilter, setChannelFilter] = useState<string>("ALL");

  const [selectedJob, setSelectedJob] = useState<OutboxJobItem | null>(null);
  const [confirmRetryJob, setConfirmRetryJob] = useState<OutboxJobItem | null>(null);
  const [retryingJobId, setRetryingJobId] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const fetchOperationalSummary = useCallback(async () => {
    try {
      const [
        healthRes,
        pendingRes,
        processingRes,
        sentRes,
        failedRes,
        deadLetterRes,
        emailRes,
        pushRes,
      ] = await Promise.all([
        apiClient.get<HealthResponse>("/health").catch((err) => {
          const msg = err instanceof ApiError ? err.message : "Failed to query /health";
          setHealthError(msg);
          return null;
        }),
        apiClient.get<OutboxJobListResponse>("/admin/outbox/jobs?status=PENDING&limit=1"),
        apiClient.get<OutboxJobListResponse>("/admin/outbox/jobs?status=PROCESSING&limit=1"),
        apiClient.get<OutboxJobListResponse>("/admin/outbox/jobs?status=SENT&limit=1"),
        apiClient.get<OutboxJobListResponse>("/admin/outbox/jobs?status=FAILED&limit=1"),
        apiClient.get<OutboxJobListResponse>("/admin/outbox/jobs?status=DEAD_LETTER&limit=1"),
        apiClient.get<OutboxJobListResponse>("/admin/outbox/jobs?channel=EMAIL&limit=1"),
        apiClient.get<OutboxJobListResponse>("/admin/outbox/jobs?channel=PUSH&limit=1"),
      ]);

      if (healthRes) {
        setHealth(healthRes.data);
        setHealthError(null);
      }

      setSummary({
        pending: pendingRes.data.total ?? 0,
        processing: processingRes.data.total ?? 0,
        sent: sentRes.data.total ?? 0,
        failed: failedRes.data.total ?? 0,
        deadLetter: deadLetterRes.data.total ?? 0,
        email: emailRes.data.total ?? 0,
        push: pushRes.data.total ?? 0,
      });
    } catch {
      // Errors on individual table fetch handle main banner
    }
  }, []);

  const fetchJobs = useCallback(async () => {
    if (authLoading || !isAdmin) return;
    try {
      setLoading(true);
      setError(null);

      const params = new URLSearchParams();
      params.append("page", String(page));
      params.append("limit", String(limit));

      let endpoint = "/admin/outbox/jobs";
      if (viewMode === "DEAD_LETTER") {
        endpoint = "/admin/outbox/dead-letter";
      } else {
        if (statusFilter !== "ALL") params.append("status", statusFilter);
        if (channelFilter !== "ALL") params.append("channel", channelFilter);
      }

      const res = await apiClient.get<OutboxJobListResponse>(`${endpoint}?${params.toString()}`);
      setJobs(res.data.items || []);
      setTotal(res.data.total || 0);
      setTotalPages(res.data.total_pages || 1);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 403) {
        setError(
          viewMode === "DEAD_LETTER"
            ? "Super Administrator privileges are required to inspect the /admin/outbox/dead-letter queue."
            : "Administrator privileges are required to view outbox operations."
        );
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Unable to load outbox jobs from the backend.");
      }
      setJobs([]);
    } finally {
      setLoading(false);
    }
  }, [authLoading, isAdmin, viewMode, statusFilter, channelFilter, page, limit]);

  useEffect(() => {
    if (!authLoading && isAdmin) {
      fetchOperationalSummary();
      fetchJobs();
    }
  }, [authLoading, isAdmin, fetchOperationalSummary, fetchJobs]);

  const handleRetryConfirm = async () => {
    if (!confirmRetryJob || retryingJobId) return;
    const target = confirmRetryJob;
    setRetryingJobId(target.id);
    setActionMessage(null);
    try {
      const res = await apiClient.post<OutboxRetryResponse>(
        `/admin/outbox/jobs/${target.id}/retry`
      );
      setActionMessage({
        type: "success",
        text: res.data.message || `Outbox job ${target.id} requeued to PENDING.`,
      });
      setConfirmRetryJob(null);
      await Promise.all([fetchOperationalSummary(), fetchJobs()]);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiError ? err.message : "Failed to requeue outbox job.";
      setActionMessage({ type: "error", text: msg });
      setConfirmRetryJob(null);
    } finally {
      setRetryingJobId(null);
    }
  };

  if (authLoading) {
    return (
      <div className="space-y-6 max-w-6xl mx-auto pb-16" aria-busy="true">
        <div className="h-10 w-72 bg-stone-200/70 rounded-lg animate-pulse" />
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 bg-white border border-stone-200 rounded-xl animate-pulse" />
          ))}
        </div>
        <div className="h-80 bg-white border border-stone-200 rounded-xl animate-pulse" />
      </div>
    );
  }

  if (!isAdmin) {
    return (
      <div className="max-w-3xl mx-auto bg-white border border-rose-200 rounded-2xl p-8 text-center space-y-3">
        <ShieldAlert className="w-10 h-10 text-rose-600 mx-auto" />
        <h1 className="text-xl font-bold text-[#1B2B48]">Administrator Access Required</h1>
        <p className="text-sm text-[#827D73]">
          Outbox monitoring and operational health endpoints are restricted to ADMIN and SUPER_ADMIN accounts.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-6xl mx-auto pb-16">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#1B2B48] tracking-tight flex items-center gap-2.5">
            <Activity className="w-7 h-7 text-[#F5B817]" />
            Operations &amp; Outbox Monitoring
          </h1>
          <p className="text-sm text-[#827D73] mt-1">
            Live backend health, transactional email &amp; push outbox queue, and dead-letter recovery.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            fetchOperationalSummary();
            fetchJobs();
          }}
          disabled={loading}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-white border border-[#EFECE6] text-sm font-semibold text-[#1B2B48] hover:bg-stone-50 transition-colors disabled:opacity-50 self-start"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          Refresh Status
        </button>
      </div>

      {/* Live System Health + Observability Boundary */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 bg-white border border-[#EFECE6] rounded-2xl p-5 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Database className="w-5 h-5 text-[#F5B817]" />
              <h2 className="text-base font-bold text-[#1B2B48]">Live Operational Status</h2>
            </div>
            <span className="text-[11px] font-semibold uppercase tracking-wider px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200">
              Live API (/health)
            </span>
          </div>

          {healthError ? (
            <div className="flex items-center gap-2 text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl p-3">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{healthError}</span>
            </div>
          ) : health ? (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="bg-[#FAF8F5] rounded-xl p-3 border border-[#EFECE6]">
                <div className="text-[#827D73]">API Status</div>
                <div className="font-bold text-[#1B2B48] mt-1 flex items-center gap-1.5 uppercase">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                  {health.status}
                </div>
              </div>
              <div className="bg-[#FAF8F5] rounded-xl p-3 border border-[#EFECE6]">
                <div className="text-[#827D73]">Database</div>
                <div className="font-bold text-[#1B2B48] mt-1">
                  {health.database.connected ? "Connected" : "Disconnected"} ({health.database.dialect})
                </div>
              </div>
              <div className="bg-[#FAF8F5] rounded-xl p-3 border border-[#EFECE6]">
                <div className="text-[#827D73]">DB Latency</div>
                <div className="font-bold text-[#1B2B48] mt-1">{health.database.latency_ms} ms</div>
              </div>
              <div className="bg-[#FAF8F5] rounded-xl p-3 border border-[#EFECE6]">
                <div className="text-[#827D73]">Environment</div>
                <div className="font-bold text-[#1B2B48] mt-1">
                  {health.environment} (v{health.version})
                </div>
              </div>
            </div>
          ) : (
            <div className="text-xs text-[#827D73]">Loading live health telemetry...</div>
          )}
        </div>

        <div className="bg-[#FAF8F5] border border-[#EFECE6] rounded-2xl p-5 space-y-2.5">
          <div className="flex items-center gap-2">
            <Info className="w-4 h-4 text-[#1B2B48]" />
            <h2 className="text-sm font-bold text-[#1B2B48]">Telemetry Availability</h2>
          </div>
          <ul className="text-xs text-[#5A554C] space-y-1.5">
            <li>
              <strong>Live:</strong> API &amp; PostgreSQL readiness, outbox queue counts, job retry &amp; error logs.
            </li>
            <li>
              <strong>Historical:</strong> Sent/failed job records &amp; audit logs (Super Admin).
            </li>
            <li>
              <strong>Unavailable:</strong> Background worker process heartbeat, uptime %, and delivery trend charts are not exposed by the backend.
            </li>
          </ul>
        </div>
      </div>

      {/* Outbox Status & Channel Summary */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
        <SummaryCard label="Pending" value={summary?.pending} icon={<Clock className="w-4 h-4 text-amber-600" />} />
        <SummaryCard label="Processing" value={summary?.processing} icon={<Loader2 className="w-4 h-4 text-blue-600" />} />
        <SummaryCard label="Sent" value={summary?.sent} icon={<Send className="w-4 h-4 text-emerald-600" />} />
        <SummaryCard label="Failed" value={summary?.failed} icon={<AlertTriangle className="w-4 h-4 text-rose-600" />} />
        <SummaryCard label="Dead Letter" value={summary?.deadLetter} icon={<ShieldAlert className="w-4 h-4 text-red-700" />} />
        <SummaryCard label="Email Jobs" value={summary?.email} icon={<Mail className="w-4 h-4 text-[#1B2B48]" />} />
        <SummaryCard label="Push Jobs" value={summary?.push} icon={<Smartphone className="w-4 h-4 text-[#1B2B48]" />} />
      </div>

      {/* Action Banner */}
      {actionMessage && (
        <div
          role="status"
          className={`flex items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm border ${
            actionMessage.type === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          <span>{actionMessage.text}</span>
          <button
            type="button"
            onClick={() => setActionMessage(null)}
            aria-label="Dismiss status message"
            className="p-1 rounded-lg hover:bg-black/5"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Outbox Jobs Workspace */}
      <div className="bg-white border border-[#EFECE6] rounded-2xl shadow-xs overflow-hidden">
        <div className="p-5 border-b border-[#EFECE6] flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setViewMode("ALL_JOBS");
                setPage(1);
              }}
              className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                viewMode === "ALL_JOBS"
                  ? "bg-[#1B2B48] text-white"
                  : "bg-[#FAF8F5] text-[#1B2B48] border border-[#EFECE6] hover:bg-stone-100"
              }`}
            >
              All Outbox Jobs
            </button>
            <button
              type="button"
              onClick={() => {
                setViewMode("DEAD_LETTER");
                setPage(1);
              }}
              className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition-colors inline-flex items-center gap-1.5 ${
                viewMode === "DEAD_LETTER"
                  ? "bg-red-700 text-white"
                  : "bg-red-50 text-red-800 border border-red-200 hover:bg-red-100"
              }`}
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              Dead-Letter Queue {isSuperAdmin ? "" : "(Super Admin)"}
            </button>
          </div>

          {viewMode === "ALL_JOBS" && (
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex items-center gap-1.5 text-xs text-[#827D73]">
                <Filter className="w-3.5 h-3.5" />
                <span>Filters:</span>
              </div>
              <select
                aria-label="Filter outbox jobs by status"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="px-3 py-1.5 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] text-xs font-medium text-[#1B2B48]"
              >
                <option value="ALL">All Statuses</option>
                <option value="PENDING">PENDING</option>
                <option value="PROCESSING">PROCESSING</option>
                <option value="SENT">SENT</option>
                <option value="FAILED">FAILED</option>
                <option value="DEAD_LETTER">DEAD_LETTER</option>
              </select>

              <select
                aria-label="Filter outbox jobs by channel"
                value={channelFilter}
                onChange={(e) => {
                  setChannelFilter(e.target.value);
                  setPage(1);
                }}
                className="px-3 py-1.5 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] text-xs font-medium text-[#1B2B48]"
              >
                <option value="ALL">All Channels</option>
                <option value="EMAIL">EMAIL</option>
                <option value="PUSH">PUSH</option>
              </select>
            </div>
          )}
        </div>

        {/* Table / States */}
        {error ? (
          <div className="p-8 text-center space-y-3">
            <AlertCircle className="w-8 h-8 text-rose-600 mx-auto" />
            <p className="text-sm font-medium text-[#1B2B48]">{error}</p>
            <button
              type="button"
              onClick={fetchJobs}
              className="px-4 py-2 rounded-xl bg-[#1B2B48] text-white text-xs font-semibold hover:opacity-90"
            >
              Retry
            </button>
          </div>
        ) : loading ? (
          <div className="p-10 text-center text-sm text-[#827D73] flex items-center justify-center gap-2">
            <Loader2 className="w-4 h-4 animate-spin" />
            Loading outbox jobs...
          </div>
        ) : jobs.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <CheckCircle2 className="w-8 h-8 text-emerald-600 mx-auto" />
            <p className="text-sm font-semibold text-[#1B2B48]">No outbox jobs match the selected filters</p>
            <p className="text-xs text-[#827D73]">
              Transactional email and push jobs appear here as notifications and workflows execute.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-[#FAF8F5] border-b border-[#EFECE6] text-[#827D73] uppercase tracking-wider text-[11px]">
                  <th className="py-3 px-4 font-semibold">Channel</th>
                  <th className="py-3 px-4 font-semibold">Template</th>
                  <th className="py-3 px-4 font-semibold">Recipient (Masked)</th>
                  <th className="py-3 px-4 font-semibold">Status</th>
                  <th className="py-3 px-4 font-semibold">Attempts</th>
                  <th className="py-3 px-4 font-semibold">Created</th>
                  <th className="py-3 px-4 font-semibold">Last Error</th>
                  <th className="py-3 px-4 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EFECE6]">
                {jobs.map((job) => (
                  <tr key={job.id} className="hover:bg-[#FAF8F5]/60 transition-colors">
                    <td className="py-3 px-4 font-semibold text-[#1B2B48]">
                      <span className="inline-flex items-center gap-1.5">
                        {job.channel === "EMAIL" ? (
                          <Mail className="w-3.5 h-3.5 text-[#1B2B48]" />
                        ) : (
                          <Smartphone className="w-3.5 h-3.5 text-[#7C3AED]" />
                        )}
                        {job.channel}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] text-[#1B2B48]">{job.template_name}</td>
                    <td className="py-3 px-4 text-[#5A554C]">{maskRecipient(job.recipient, job.channel)}</td>
                    <td className="py-3 px-4">
                      <span
                        className={`inline-flex px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${
                          STATUS_BADGE_STYLES[job.status] || "bg-stone-100 text-stone-800 border-stone-200"
                        }`}
                      >
                        {job.status}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-[#1B2B48]">
                      {job.attempts} / {job.max_retries}
                    </td>
                    <td className="py-3 px-4 text-[#5A554C] whitespace-nowrap">
                      {new Date(job.created_at).toLocaleString()}
                    </td>
                    <td className="py-3 px-4 max-w-[220px] truncate text-rose-700" title={job.last_error || ""}>
                      {job.last_error || "—"}
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap space-x-2">
                      <button
                        type="button"
                        onClick={() => setSelectedJob(job)}
                        aria-label={`Inspect outbox job ${job.id}`}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[#EFECE6] text-[#1B2B48] hover:bg-stone-100 font-medium"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Inspect
                      </button>
                      {isRetryable(job) && (
                        <button
                          type="button"
                          onClick={() => setConfirmRetryJob(job)}
                          disabled={retryingJobId === job.id}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#F5B817] text-[#1B2B48] font-semibold hover:opacity-90 disabled:opacity-50"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          Retry
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        <div className="px-5 py-3.5 border-t border-[#EFECE6] bg-[#FAF8F5] flex items-center justify-between text-xs text-[#5A554C]">
          <span>
            Total Records: <strong className="text-[#1B2B48]">{total}</strong> (Page {page} of {totalPages})
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page <= 1 || loading}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[#EFECE6] bg-white text-[#1B2B48] disabled:opacity-40"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              Previous
            </button>
            <button
              type="button"
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              disabled={page >= totalPages || loading}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[#EFECE6] bg-white text-[#1B2B48] disabled:opacity-40"
            >
              Next
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Inspect Job Modal */}
      {selectedJob && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Inspect Outbox Job"
          className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4"
        >
          <div className="bg-white rounded-2xl border border-[#EFECE6] max-w-2xl w-full p-6 space-y-4 shadow-xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-[#EFECE6] pb-3">
              <h3 className="text-base font-bold text-[#1B2B48]">Outbox Job Details</h3>
              <button
                type="button"
                onClick={() => setSelectedJob(null)}
                aria-label="Close job details"
                className="p-1.5 rounded-lg hover:bg-stone-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <span className="text-[#827D73]">Job ID:</span>
                <p className="font-mono text-[#1B2B48] break-all">{selectedJob.id}</p>
              </div>
              <div>
                <span className="text-[#827D73]">Status / Channel:</span>
                <p className="font-semibold text-[#1B2B48]">
                  {selectedJob.status} ({selectedJob.channel})
                </p>
              </div>
              <div>
                <span className="text-[#827D73]">Recipient (Masked):</span>
                <p className="text-[#1B2B48]">{maskRecipient(selectedJob.recipient, selectedJob.channel)}</p>
              </div>
              <div>
                <span className="text-[#827D73]">Worker / Lock:</span>
                <p className="text-[#1B2B48]">
                  {selectedJob.worker_id || "—"} {selectedJob.locked_at ? `@ ${new Date(selectedJob.locked_at).toLocaleString()}` : ""}
                </p>
              </div>
              <div>
                <span className="text-[#827D73]">Scheduled At:</span>
                <p className="text-[#1B2B48]">{new Date(selectedJob.scheduled_at).toLocaleString()}</p>
              </div>
              <div>
                <span className="text-[#827D73]">Sent At:</span>
                <p className="text-[#1B2B48]">{selectedJob.sent_at ? new Date(selectedJob.sent_at).toLocaleString() : "—"}</p>
              </div>
            </div>

            {selectedJob.last_error && (
              <div className="bg-rose-50 border border-rose-200 rounded-xl p-3 text-xs text-rose-900">
                <strong>Last Error:</strong> {selectedJob.last_error}
              </div>
            )}

            <div>
              <div className="text-xs font-semibold text-[#1B2B48] mb-1">
                Sanitized Payload (Sensitive fields redacted)
              </div>
              <pre className="bg-[#FAF8F5] border border-[#EFECE6] rounded-xl p-3 text-[11px] overflow-x-auto text-[#1B2B48]">
                {JSON.stringify(sanitizePayload(selectedJob.payload), null, 2)}
              </pre>
            </div>
          </div>
        </div>
      )}

      {/* Retry Confirmation Modal */}
      {confirmRetryJob && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirm Outbox Job Retry"
          className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4"
        >
          <div className="bg-white rounded-2xl border border-[#EFECE6] max-w-md w-full p-6 space-y-4 shadow-xl">
            <h3 className="text-base font-bold text-[#1B2B48]">Requeue Outbox Job?</h3>
            <p className="text-xs text-[#5A554C]">
              This will reset job <code className="font-mono">{confirmRetryJob.id}</code> (
              {confirmRetryJob.channel} · {confirmRetryJob.template_name}) from{" "}
              <strong>{confirmRetryJob.status}</strong> back to <strong>PENDING</strong> and log an
              immutable audit entry.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmRetryJob(null)}
                disabled={Boolean(retryingJobId)}
                className="px-4 py-2 rounded-xl border border-[#EFECE6] text-xs font-semibold text-[#1B2B48]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleRetryConfirm}
                disabled={Boolean(retryingJobId)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#F5B817] text-[#1B2B48] text-xs font-bold disabled:opacity-50"
              >
                {retryingJobId ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RotateCcw className="w-3.5 h-3.5" />}
                Confirm Retry
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function SummaryCard({
  label,
  value,
  icon,
}: {
  label: string;
  value: number | undefined;
  icon: React.ReactNode;
}) {
  return (
    <div className="bg-white border border-[#EFECE6] rounded-2xl p-4 shadow-xs">
      <div className="flex items-center justify-between text-xs text-[#827D73]">
        <span>{label}</span>
        {icon}
      </div>
      <div className="text-xl font-bold text-[#1B2B48] mt-1.5">
        {value === undefined ? "—" : value}
      </div>
    </div>
  );
}
