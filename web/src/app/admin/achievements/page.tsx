"use client";

import { usePageLoad } from "@/lib/use-page-load";
import Image from "next/image";
import React, { useCallback, useMemo, useState } from "react";
import {
  Award,
  CalendarCheck,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import { apiClient } from "@/lib/api-client";

interface AdminAchievementCatalogueItem {
  id: string;
  code: string;
  title: string;
  description: string;
  icon_url: string;
  category: string;
  tier: string;
  criteria_type: string;
  criteria_threshold: string | number;
  target_unit: string;
  evaluation_scope: string;
  criteria_config: Record<string, unknown>;
  sort_order: number;
  is_active: boolean;
  total_awarded_count: number;
  created_at: string;
  updated_at: string;
}

interface AdminAchievementCatalogueResponse {
  items: AdminAchievementCatalogueItem[];
  total: number;
}

interface AdminBadgeAwardItem {
  award_id: string;
  volunteer_profile_id: string;
  volunteer_name: string;
  volunteer_email: string;
  badge_id: string;
  badge_code: string;
  badge_title: string;
  awarded_at: string;
  achievement_value: string | number | null;
  evaluation_period: string;
  evidence_metadata: Record<string, unknown>;
  status: string;
  revoked_at: string | null;
  revocation_reason: string | null;
}

interface AdminBadgeAwardsListResponse {
  items: AdminBadgeAwardItem[];
  total: number;
  page: number;
  page_size: number;
}

interface AdminAchievementOverviewResponse {
  total_definitions: number;
  active_definitions: number;
  inactive_definitions: number;
  total_awards: number;
  revoked_awards: number;
  monthly_awards: number;
  quarterly_awards: number;
  awards_by_tier: Record<string, number>;
  recent_unlocks: AdminBadgeAwardItem[];
}

interface PeriodEvaluationResponse {
  period_type: string;
  period_key: string;
  awards_granted: number;
}

function resolveBadgeAssetSrc(iconUrl: string): string {
  const file = iconUrl.split("/").pop() || "";
  if (file.endsWith(".png")) {
    return `/assets/badges/${file}`;
  }
  return "/assets/badges/bdg_01_first_spark.png";
}

function getTierBadgeStyle(tier: string): string {
  switch (tier.toUpperCase()) {
    case "PLATINUM":
      return "bg-[#1B2B48] text-white border-[#1B2B48]";
    case "GOLD":
      return "bg-[#F5B817]/20 text-[#8A6100] border-[#F5B817]/50";
    case "SILVER":
      return "bg-slate-100 text-slate-700 border-slate-300";
    case "BRONZE":
      return "bg-amber-50 text-amber-800 border-amber-300";
    default:
      return "bg-[#FAF8F5] text-[#1B2B48] border-[#EFECE6]";
  }
}

function isPeriodFinalizedIST(periodType: "MONTH" | "QUARTER", periodKey: string): boolean {
  const now = new Date();
  // Convert current UTC time to IST (UTC+5:30)
  const istMs = now.getTime() + 5.5 * 60 * 60 * 1000;
  const istDate = new Date(istMs);
  const istYear = istDate.getUTCFullYear();
  const istMonth = istDate.getUTCMonth() + 1;

  if (periodType === "MONTH") {
    const match = /^(\d{4})-(\d{2})$/.exec(periodKey.trim());
    if (!match) return false;
    const y = Number(match[1]);
    const m = Number(match[2]);
    if (m < 1 || m > 12) return false;
    return y < istYear || (y === istYear && m < istMonth);
  }

  const qMatch = /^(\d{4})-Q([1-4])$/.exec(periodKey.trim());
  if (!qMatch) return false;
  const y = Number(qMatch[1]);
  const q = Number(qMatch[2]);
  const currentQ = Math.floor((istMonth - 1) / 3) + 1;
  return y < istYear || (y === istYear && q < currentQ);
}

function defaultFinalizedPeriod(periodType: "MONTH" | "QUARTER"): string {
  const now = new Date();
  const istDate = new Date(now.getTime() + 5.5 * 60 * 60 * 1000);
  const y = istDate.getUTCFullYear();
  const m = istDate.getUTCMonth() + 1;
  if (periodType === "MONTH") {
    const prevM = m === 1 ? 12 : m - 1;
    const prevY = m === 1 ? y - 1 : y;
    return `${prevY}-${String(prevM).padStart(2, "0")}`;
  }
  const currQ = Math.floor((m - 1) / 3) + 1;
  const prevQ = currQ === 1 ? 4 : currQ - 1;
  const prevY = currQ === 1 ? y - 1 : y;
  return `${prevY}-Q${prevQ}`;
}

export default function AdminAchievementsPage() {
  const [overview, setOverview] = useState<AdminAchievementOverviewResponse | null>(null);
  const [catalogue, setCatalogue] = useState<AdminAchievementCatalogueItem[]>([]);
  const [awards, setAwards] = useState<AdminBadgeAwardItem[]>([]);
  const [awardsTotal, setAwardsTotal] = useState(0);
  const [awardsPage, setAwardsPage] = useState(1);
  const pageSize = 15;

  const [loading, setLoading] = useState(true);
  const [awardsLoading, setAwardsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Filters
  const [selectedBadgeFilter, setSelectedBadgeFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // Modals
  const [inspectedBadge, setInspectedBadge] = useState<AdminAchievementCatalogueItem | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<AdminBadgeAwardItem | null>(null);
  const [revokeReason, setRevokeReason] = useState("");
  const [revoking, setRevoking] = useState(false);

  // Period Evaluation
  const [periodType, setPeriodType] = useState<"MONTH" | "QUARTER">("MONTH");
  const [periodKey, setPeriodKey] = useState<string>(() => defaultFinalizedPeriod("MONTH"));
  const [confirmPeriodOpen, setConfirmPeriodOpen] = useState(false);
  const [evaluatingPeriod, setEvaluatingPeriod] = useState(false);

  const periodFinalized = useMemo(
    () => isPeriodFinalizedIST(periodType, periodKey),
    [periodType, periodKey]
  );

  const loadCoreData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ovRes, catRes] = await Promise.all([
        apiClient.get<AdminAchievementOverviewResponse>("/admin/achievements/overview"),
        apiClient.get<AdminAchievementCatalogueResponse>("/admin/achievements"),
      ]);
      setOverview(ovRes.data);
      setCatalogue(catRes.data?.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load achievement management data.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadAwards = useCallback(async () => {
    setAwardsLoading(true);
    try {
      const params: Record<string, string | number> = {
        page: awardsPage,
        page_size: pageSize,
      };
      if (selectedBadgeFilter) params.badge_id = selectedBadgeFilter;
      if (statusFilter !== "ALL") params.status = statusFilter;
      if (searchQuery.trim()) params.search = searchQuery.trim();

      const res = await apiClient.get<AdminBadgeAwardsListResponse>(
        "/admin/achievements/awards",
        { params }
      );
      setAwards(res.data?.items || []);
      setAwardsTotal(res.data?.total || 0);
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to load award history.",
      });
    } finally {
      setAwardsLoading(false);
    }
  }, [awardsPage, selectedBadgeFilter, statusFilter, searchQuery]);

  usePageLoad(loadCoreData);

  usePageLoad(loadAwards);

  const handleToggleBadgeActive = async (badge: AdminAchievementCatalogueItem) => {
    setFeedback(null);
    try {
      await apiClient.patch(`/admin/achievements/${badge.id}`, {
        is_active: !badge.is_active,
      });
      setFeedback({
        type: "success",
        text: `${badge.code} (${badge.title}) is now ${!badge.is_active ? "Active" : "Inactive"}.`,
      });
      await loadCoreData();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to update badge status.",
      });
    }
  };

  const handleEvaluatePeriod = async () => {
    if (!periodFinalized) return;
    setEvaluatingPeriod(true);
    setFeedback(null);
    try {
      const res = await apiClient.post<PeriodEvaluationResponse>(
        "/admin/achievements/evaluate-period",
        {
          period_type: periodType,
          period_key: periodKey.trim(),
        }
      );
      setConfirmPeriodOpen(false);
      setFeedback({
        type: "success",
        text: `Evaluated ${res.data.period_type} ${res.data.period_key}: ${res.data.awards_granted} new award(s) granted.`,
      });
      await Promise.all([loadCoreData(), loadAwards()]);
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "Period evaluation failed.",
      });
    } finally {
      setEvaluatingPeriod(false);
    }
  };

  const handleRevokeSubmit = async () => {
    if (!revokeTarget || revokeReason.trim().length < 5) return;
    setRevoking(true);
    setFeedback(null);
    try {
      await apiClient.post(`/admin/achievements/awards/${revokeTarget.award_id}/revoke`, {
        reason: revokeReason.trim(),
      });
      setFeedback({
        type: "success",
        text: `Revoked ${revokeTarget.badge_code} award for ${revokeTarget.volunteer_name}.`,
      });
      setRevokeTarget(null);
      setRevokeReason("");
      await Promise.all([loadCoreData(), loadAwards()]);
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to revoke award.",
      });
    } finally {
      setRevoking(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(awardsTotal / pageSize));

  return (
    <div className="min-h-screen bg-[#FAF8F5] text-[#1B2B48] p-4 sm:p-6 lg:p-8 space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#827D73]">
            <Award className="w-4 h-4 text-[#F5B817]" />
            Maatram Gamification Administration
          </span>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#1B2B48] mt-1">
            Digital Badges & Achievements
          </h1>
          <p className="text-sm text-[#827D73] mt-1">
            Manage all 19 mentor-approved badges, inspect volunteer awards, run finalized period
            rankings, and audit revocations.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            void loadCoreData();
            void loadAwards();
          }}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-2xl bg-white border border-[#EFECE6] text-sm font-semibold text-[#1B2B48] hover:border-[#F5B817] transition-colors self-start sm:self-auto"
        >
          <RefreshCw className="w-4 h-4" />
          Refresh Data
        </button>
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div
          role="status"
          className={`flex items-center justify-between gap-3 p-4 rounded-2xl border text-sm font-medium ${
            feedback.type === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : "bg-red-50 border-red-200 text-red-900"
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === "success" ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            ) : (
              <XCircle className="w-4 h-4 text-red-600 shrink-0" />
            )}
            <span>{feedback.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            aria-label="Dismiss notification"
            className="p-1 rounded-lg hover:bg-black/5"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {error && (
        <div className="p-6 rounded-3xl bg-red-50 border border-red-200 text-red-900 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <ShieldAlert className="w-5 h-5 text-red-600 shrink-0" />
            <span className="text-sm font-medium">{error}</span>
          </div>
          <button
            type="button"
            onClick={() => void loadCoreData()}
            className="px-4 py-2 rounded-xl bg-white border border-red-200 text-xs font-bold text-red-800 hover:bg-red-100"
          >
            Retry
          </button>
        </div>
      )}

      {/* A. Achievement Overview */}
      <section aria-labelledby="overview-heading" className="space-y-4">
        <h2 id="overview-heading" className="text-lg font-bold text-[#1B2B48]">
          Achievement Overview
        </h2>
        {loading && !overview ? (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            {[1, 2, 3, 4].map((i) => (
              <div
                key={i}
                className="h-28 rounded-3xl bg-white border border-[#EFECE6] animate-pulse"
              />
            ))}
          </div>
        ) : (
          overview && (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="p-5 rounded-3xl bg-white border border-[#EFECE6] shadow-xs">
                  <p className="text-xs font-semibold text-[#827D73] uppercase tracking-wide">
                    Badge Definitions
                  </p>
                  <p className="text-2xl font-bold text-[#1B2B48] mt-2">
                    {overview.total_definitions}
                  </p>
                  <p className="text-xs text-[#827D73] mt-1">
                    {overview.active_definitions} active · {overview.inactive_definitions} inactive
                  </p>
                </div>
                <div className="p-5 rounded-3xl bg-white border border-[#EFECE6] shadow-xs">
                  <p className="text-xs font-semibold text-[#827D73] uppercase tracking-wide">
                    Total Earned Awards
                  </p>
                  <p className="text-2xl font-bold text-[#1B2B48] mt-2">{overview.total_awards}</p>
                  <p className="text-xs text-[#827D73] mt-1">
                    {overview.revoked_awards} revoked
                  </p>
                </div>
                <div className="p-5 rounded-3xl bg-white border border-[#EFECE6] shadow-xs">
                  <p className="text-xs font-semibold text-[#827D73] uppercase tracking-wide">
                    Period Activity
                  </p>
                  <p className="text-2xl font-bold text-[#1B2B48] mt-2">
                    {overview.monthly_awards + overview.quarterly_awards}
                  </p>
                  <p className="text-xs text-[#827D73] mt-1">
                    {overview.monthly_awards} monthly · {overview.quarterly_awards} quarterly
                  </p>
                </div>
                <div className="p-5 rounded-3xl bg-white border border-[#EFECE6] shadow-xs">
                  <p className="text-xs font-semibold text-[#827D73] uppercase tracking-wide">
                    Awards by Tier
                  </p>
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {Object.keys(overview.awards_by_tier).length === 0 ? (
                      <span className="text-xs text-[#827D73]">No awards yet</span>
                    ) : (
                      Object.entries(overview.awards_by_tier).map(([tier, count]) => (
                        <span
                          key={tier}
                          className={`text-[11px] font-bold px-2 py-0.5 rounded-full border ${getTierBadgeStyle(tier)}`}
                        >
                          {tier}: {count}
                        </span>
                      ))
                    )}
                  </div>
                </div>
              </div>

              {overview.recent_unlocks.length > 0 && (
                <div className="p-5 rounded-3xl bg-white border border-[#EFECE6]">
                  <h3 className="text-sm font-bold text-[#1B2B48] flex items-center gap-2 mb-3">
                    <Sparkles className="w-4 h-4 text-[#F5B817]" />
                    Recent Badge Unlocks
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                    {overview.recent_unlocks.slice(0, 6).map((u) => (
                      <div
                        key={u.award_id}
                        className="flex items-center justify-between gap-3 p-3 rounded-2xl bg-[#FAF8F5] border border-[#EFECE6]"
                      >
                        <div className="min-w-0">
                          <p className="text-sm font-semibold text-[#1B2B48] truncate">
                            {u.volunteer_name}
                          </p>
                          <p className="text-xs text-[#827D73] truncate">
                            {u.badge_code} · {u.badge_title} ({u.evaluation_period})
                          </p>
                        </div>
                        <span className="text-[11px] text-[#827D73] shrink-0">
                          {new Date(u.awarded_at).toLocaleDateString()}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )
        )}
      </section>

      {/* D. Manual Period Evaluation */}
      <section
        aria-labelledby="period-eval-heading"
        className="p-6 rounded-3xl bg-white border border-[#EFECE6] space-y-4"
      >
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
          <div>
            <h2 id="period-eval-heading" className="text-lg font-bold text-[#1B2B48] flex items-center gap-2">
              <CalendarCheck className="w-5 h-5 text-[#F5B817]" />
              Finalized Period Ranking Evaluation (BDG-10 & BDG-11)
            </h2>
            <p className="text-xs text-[#827D73] mt-1">
              Rankings for Impact Champion (Monthly #1) and Top 10 Trailblazer (Quarterly Top 10)
              are evaluated only after their Asia/Kolkata calendar period has finalized.
            </p>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-end gap-4">
          <div className="space-y-1.5">
            <label htmlFor="period-type" className="block text-xs font-bold text-[#1B2B48]">
              Period Type
            </label>
            <select
              id="period-type"
              value={periodType}
              onChange={(e) => {
                const next = e.target.value as "MONTH" | "QUARTER";
                setPeriodType(next);
                setPeriodKey(defaultFinalizedPeriod(next));
              }}
              className="px-3.5 py-2.5 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] text-sm font-medium text-[#1B2B48]"
            >
              <option value="MONTH">Monthly (BDG-11 Impact Champion)</option>
              <option value="QUARTER">Quarterly (BDG-10 Top 10 Trailblazer)</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="period-key" className="block text-xs font-bold text-[#1B2B48]">
              Period Key ({periodType === "MONTH" ? "YYYY-MM" : "YYYY-Qn"})
            </label>
            <input
              id="period-key"
              type="text"
              value={periodKey}
              onChange={(e) => setPeriodKey(e.target.value)}
              placeholder={periodType === "MONTH" ? "2026-11" : "2026-Q3"}
              className="px-3.5 py-2.5 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] text-sm font-medium text-[#1B2B48] w-full sm:w-44"
            />
          </div>

          <button
            type="button"
            disabled={!periodFinalized || evaluatingPeriod}
            onClick={() => setConfirmPeriodOpen(true)}
            className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-2xl bg-[#F5B817] text-[#1B2B48] font-bold text-sm hover:bg-[#e5aa10] disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
          >
            <Play className="w-4 h-4" />
            Evaluate Period
          </button>
        </div>

        {!periodFinalized && (
          <p className="text-xs font-semibold text-amber-800 bg-amber-50 border border-amber-200 px-3.5 py-2 rounded-xl inline-flex items-center gap-2">
            <Clock className="w-4 h-4 shrink-0" />
            Period &ldquo;{periodKey}&rdquo; is either invalid or has not finalized yet in
            Asia/Kolkata. Unfinished periods cannot be evaluated.
          </p>
        )}
      </section>

      {/* B. Badge Management (19 Official Badges) */}
      <section aria-labelledby="catalogue-heading" className="space-y-4">
        <h2 id="catalogue-heading" className="text-lg font-bold text-[#1B2B48]">
          Badge Catalogue ({catalogue.length} Definitions)
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {catalogue.map((badge) => (
            <div
              key={badge.id}
              className={`p-5 rounded-3xl bg-white border transition-colors flex flex-col justify-between gap-4 ${
                badge.is_active ? "border-[#EFECE6]" : "border-slate-200 opacity-75"
              }`}
            >
              <div className="flex items-start gap-4">
                <Image
                  width={160}
                  height={160}
                  unoptimized
                  src={resolveBadgeAssetSrc(badge.icon_url)}
                  alt={badge.title}
                  className={`w-16 h-16 object-contain shrink-0 ${
                    badge.is_active ? "" : "grayscale"
                  }`}
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-[#827D73]">{badge.code}</span>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${getTierBadgeStyle(badge.tier)}`}
                    >
                      {badge.tier}
                    </span>
                  </div>
                  <h3 className="text-base font-bold text-[#1B2B48] mt-0.5 truncate">
                    {badge.title}
                  </h3>
                  <p className="text-xs text-[#827D73] mt-1 line-clamp-2">{badge.description}</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[#EFECE6] text-xs">
                <div className="flex items-center gap-2 text-[#827D73]">
                  <span className="font-semibold text-[#1B2B48]">
                    {badge.total_awarded_count}
                  </span>{" "}
                  earned · <span>{badge.evaluation_scope}</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setInspectedBadge(badge)}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] font-semibold text-[#1B2B48] hover:border-[#F5B817]"
                  >
                    <Eye className="w-3.5 h-3.5" />
                    Inspect
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedBadgeFilter(badge.id);
                      setAwardsPage(1);
                    }}
                    className="px-2.5 py-1.5 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] font-semibold text-[#1B2B48] hover:border-[#F5B817]"
                  >
                    Awards
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleToggleBadgeActive(badge)}
                    className={`px-2.5 py-1.5 rounded-xl font-bold border ${
                      badge.is_active
                        ? "bg-emerald-50 text-emerald-800 border-emerald-200 hover:bg-emerald-100"
                        : "bg-slate-100 text-slate-700 border-slate-300 hover:bg-slate-200"
                    }`}
                  >
                    {badge.is_active ? "Active" : "Inactive"}
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* C. Award Management & E. Revocation */}
      <section
        aria-labelledby="awards-heading"
        className="p-6 rounded-3xl bg-white border border-[#EFECE6] space-y-4"
      >
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <h2 id="awards-heading" className="text-lg font-bold text-[#1B2B48]">
            Award History & Revocation ({awardsTotal})
          </h2>
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative">
              <Search className="w-4 h-4 text-[#827D73] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setAwardsPage(1);
                }}
                placeholder="Search volunteer, badge, period..."
                className="pl-9 pr-3 py-2 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] text-sm text-[#1B2B48] w-60"
              />
            </div>

            <select
              aria-label="Filter by badge"
              value={selectedBadgeFilter}
              onChange={(e) => {
                setSelectedBadgeFilter(e.target.value);
                setAwardsPage(1);
              }}
              className="px-3 py-2 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] text-sm text-[#1B2B48]"
            >
              <option value="">All Badges</option>
              {catalogue.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} — {b.title}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by award status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setAwardsPage(1);
              }}
              className="px-3 py-2 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] text-sm text-[#1B2B48]"
            >
              <option value="ALL">All Statuses</option>
              <option value="EARNED">Earned</option>
              <option value="REVOKED">Revoked</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[#EFECE6] text-xs uppercase tracking-wider text-[#827D73]">
                <th className="py-3 pr-4">Volunteer</th>
                <th className="py-3 pr-4">Badge</th>
                <th className="py-3 pr-4">Period</th>
                <th className="py-3 pr-4">Awarded At</th>
                <th className="py-3 pr-4">Status</th>
                <th className="py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EFECE6]">
              {awardsLoading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-[#827D73]">
                    Loading award history...
                  </td>
                </tr>
              ) : awards.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-[#827D73]">
                    No awards match the current filters.
                  </td>
                </tr>
              ) : (
                awards.map((award) => (
                  <tr key={award.award_id} className="hover:bg-[#FAF8F5]/60">
                    <td className="py-3.5 pr-4">
                      <p className="font-semibold text-[#1B2B48]">{award.volunteer_name}</p>
                      <p className="text-xs text-[#827D73]">{award.volunteer_email}</p>
                    </td>
                    <td className="py-3.5 pr-4">
                      <p className="font-semibold text-[#1B2B48]">
                        {award.badge_code} · {award.badge_title}
                      </p>
                      {award.achievement_value !== null && (
                        <p className="text-xs text-[#827D73]">Value: {award.achievement_value}</p>
                      )}
                    </td>
                    <td className="py-3.5 pr-4 font-medium">{award.evaluation_period}</td>
                    <td className="py-3.5 pr-4 text-xs text-[#827D73]">
                      {new Date(award.awarded_at).toLocaleString()}
                    </td>
                    <td className="py-3.5 pr-4">
                      {award.status === "REVOKED" ? (
                        <div>
                          <span className="inline-flex px-2.5 py-0.5 rounded-full text-xs font-bold bg-red-50 text-red-800 border border-red-200">
                            REVOKED
                          </span>
                          {award.revocation_reason && (
                            <p className="text-xs text-red-700 mt-1 max-w-xs">
                              {award.revocation_reason}
                            </p>
                          )}
                        </div>
                      ) : (
                        <span className="inline-flex px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">
                          EARNED
                        </span>
                      )}
                    </td>
                    <td className="py-3.5 text-right">
                      {award.status === "EARNED" ? (
                        <button
                          type="button"
                          onClick={() => {
                            setRevokeTarget(award);
                            setRevokeReason("");
                          }}
                          className="px-3 py-1.5 rounded-xl bg-red-50 border border-red-200 text-xs font-bold text-red-800 hover:bg-red-100"
                        >
                          Revoke
                        </button>
                      ) : (
                        <span className="text-xs text-[#827D73]">Audited</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="flex items-center justify-between pt-2 text-xs text-[#827D73]">
          <span>
            Page {awardsPage} of {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={awardsPage <= 1}
              onClick={() => setAwardsPage((p) => Math.max(1, p - 1))}
              className="p-2 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] disabled:opacity-40"
              aria-label="Previous page"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              type="button"
              disabled={awardsPage >= totalPages}
              onClick={() => setAwardsPage((p) => Math.min(totalPages, p + 1))}
              className="p-2 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] disabled:opacity-40"
              aria-label="Next page"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </section>

      {/* Inspect Badge Modal */}
      {inspectedBadge && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl border border-[#EFECE6] max-w-lg w-full p-6 space-y-4 shadow-xl">
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-center gap-4">
                <Image
                  width={160}
                  height={160}
                  unoptimized
                  src={resolveBadgeAssetSrc(inspectedBadge.icon_url)}
                  alt={inspectedBadge.title}
                  className="w-16 h-16 object-contain"
                />
                <div>
                  <p className="text-xs font-bold text-[#827D73]">
                    {inspectedBadge.code} · {inspectedBadge.category}
                  </p>
                  <h3 className="text-xl font-bold text-[#1B2B48]">{inspectedBadge.title}</h3>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setInspectedBadge(null)}
                aria-label="Close modal"
                className="p-1.5 rounded-xl hover:bg-[#FAF8F5]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-sm text-[#1B2B48]">{inspectedBadge.description}</p>
            <div className="p-4 rounded-2xl bg-[#FAF8F5] border border-[#EFECE6] text-xs space-y-1.5">
              <p>
                <strong>Tier:</strong> {inspectedBadge.tier}
              </p>
              <p>
                <strong>Evaluation Scope:</strong> {inspectedBadge.evaluation_scope}
              </p>
              <p>
                <strong>Criteria Type:</strong> {inspectedBadge.criteria_type}
              </p>
              <p>
                <strong>Target:</strong> {inspectedBadge.criteria_threshold}{" "}
                {inspectedBadge.target_unit}
              </p>
              <p>
                <strong>Total Earned:</strong> {inspectedBadge.total_awarded_count}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Period Evaluation Confirmation Modal */}
      {confirmPeriodOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl border border-[#EFECE6] max-w-md w-full p-6 space-y-4 shadow-xl">
            <h3 className="text-lg font-bold text-[#1B2B48]">Confirm Period Evaluation</h3>
            <p className="text-sm text-[#827D73]">
              Run ranking evaluation for <strong>{periodType}</strong>{" "}
              <strong>{periodKey}</strong>? Eligible volunteers will receive awards and unlock
              notifications atomically.
            </p>
            <div className="flex justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setConfirmPeriodOpen(false)}
                className="px-4 py-2 rounded-xl border border-[#EFECE6] text-sm font-semibold text-[#1B2B48]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={evaluatingPeriod}
                onClick={() => void handleEvaluatePeriod()}
                className="px-4 py-2 rounded-xl bg-[#F5B817] text-sm font-bold text-[#1B2B48] hover:bg-[#e5aa10]"
              >
                {evaluatingPeriod ? "Evaluating..." : "Confirm & Run"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Revoke Award Modal */}
      {revokeTarget && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl border border-[#EFECE6] max-w-md w-full p-6 space-y-4 shadow-xl">
            <h3 className="text-lg font-bold text-[#1B2B48]">Revoke Volunteer Award</h3>
            <p className="text-sm text-[#827D73]">
              Revoking <strong>{revokeTarget.badge_code}</strong> ({revokeTarget.badge_title}) for{" "}
              <strong>{revokeTarget.volunteer_name}</strong> ({revokeTarget.evaluation_period}).
              This action is recorded in the immutable audit log.
            </p>
            <div className="space-y-1.5">
              <label htmlFor="revoke-reason" className="block text-xs font-bold text-[#1B2B48]">
                Mandatory Reason (minimum 5 characters)
              </label>
              <textarea
                id="revoke-reason"
                rows={3}
                value={revokeReason}
                onChange={(e) => setRevokeReason(e.target.value)}
                placeholder="Explain why this award is being revoked..."
                className="w-full px-3.5 py-2.5 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] text-sm text-[#1B2B48]"
              />
            </div>
            <div className="flex justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setRevokeTarget(null)}
                className="px-4 py-2 rounded-xl border border-[#EFECE6] text-sm font-semibold text-[#1B2B48]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={revokeReason.trim().length < 5 || revoking}
                onClick={() => void handleRevokeSubmit()}
                className="px-4 py-2 rounded-xl bg-red-600 text-sm font-bold text-white hover:bg-red-700 disabled:opacity-45"
              >
                {revoking ? "Revoking..." : "Confirm Revocation"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
