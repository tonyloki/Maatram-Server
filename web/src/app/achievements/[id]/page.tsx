"use client";

import { usePageLoad } from "@/lib/use-page-load";
import Image from "next/image";
import React, { Suspense, useCallback, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Award,
  CheckCircle2,
  Clock,
  Loader2,
  Lock,
  ShieldAlert,
} from "lucide-react";
import { VolunteerShell } from "@/components/navigation/volunteer-shell";
import { apiClient } from "@/lib/api-client";
import { useYearFilter } from "@/lib/year-filter-context";
import { AchievementBadge } from "@/types";

function resolveBadgeAssetSrc(iconUrl?: string): string {
  const file = (iconUrl || "").split("/").pop() || "";
  if (file.endsWith(".png")) {
    return `/assets/badges/${file}`;
  }
  return "/assets/badges/01_first_spark_starter.png";
}

function AchievementDetailContent() {
  const params = useParams<{ id: string }>();
  const badgeId = params?.id || "";
  const { selectedYear } = useYearFilter();

  const [badge, setBadge] = useState<AchievementBadge | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    if (!badgeId) {
      setError("Invalid badge identifier.");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient<AchievementBadge>(`/gamification/achievements/${badgeId}`, {
        params: { cycle_year: selectedYear },
      });
      setBadge(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Badge details could not be loaded or do not exist."
      );
      setBadge(null);
    } finally {
      setLoading(false);
    }
  }, [badgeId, selectedYear]);

  usePageLoad(loadDetail);

  return (
    <VolunteerShell>
      <div className="max-w-3xl mx-auto space-y-6 pb-16">
        <div className="flex items-center justify-between">
          <Link
            href="/volunteer/profile"
            className="inline-flex items-center gap-2 text-sm font-bold text-[#1B2B48] hover:text-[#B45309] transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Profile & Achievements
          </Link>
        </div>

        {loading ? (
          <div className="p-12 rounded-3xl bg-white border border-[#EFECE6] flex flex-col items-center justify-center gap-3">
            <Loader2 className="w-8 h-8 animate-spin text-[#F5B817]" />
            <p className="text-sm font-medium text-[#827D73]">Loading badge details...</p>
          </div>
        ) : error || !badge ? (
          <div className="p-8 rounded-3xl bg-white border border-red-200 text-center space-y-4">
            <ShieldAlert className="w-10 h-10 text-red-500 mx-auto" />
            <h1 className="text-xl font-bold text-[#1B2B48]">Badge Unavailable</h1>
            <p className="text-sm text-[#827D73] max-w-md mx-auto">
              {error || "This achievement could not be found."}
            </p>
            <div className="flex items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => void loadDetail()}
                className="px-4 py-2 rounded-xl bg-[#F5B817] text-[#1B2B48] text-sm font-bold"
              >
                Retry
              </button>
              <Link
                href="/volunteer/notifications"
                className="px-4 py-2 rounded-xl border border-[#EFECE6] text-sm font-semibold text-[#1B2B48]"
              >
                Back to Notifications
              </Link>
            </div>
          </div>
        ) : (
          <div className="p-6 sm:p-8 rounded-3xl bg-white border border-[#EFECE6] shadow-xs space-y-6">
            <div className="flex flex-col sm:flex-row items-center gap-6">
              <div className="relative w-32 h-32 shrink-0 flex items-center justify-center rounded-3xl bg-[#FAF8F5] border border-[#EFECE6] p-3">
                <Image
                  width={160}
                  height={160}
                  unoptimized
                  src={resolveBadgeAssetSrc(badge.icon_url)}
                  alt={badge.title}
                  className={`w-full h-full object-contain ${
                    badge.is_earned ? "" : "grayscale opacity-60"
                  }`}
                />
                {!badge.is_earned && (
                  <span className="absolute bottom-2 right-2 p-1.5 rounded-full bg-white border border-[#EFECE6] shadow-xs">
                    <Lock className="w-3.5 h-3.5 text-[#827D73]" />
                  </span>
                )}
              </div>

              <div className="flex-1 text-center sm:text-left space-y-2">
                <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2">
                  <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-[#FAF8F5] border border-[#EFECE6] text-[#827D73]">
                    {badge.code}
                  </span>
                  {badge.tier && (
                    <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-[#F5B817]/20 border border-[#F5B817]/40 text-[#8A6100]">
                      {badge.tier}
                    </span>
                  )}
                  <span
                    className={`inline-flex items-center gap-1 text-xs font-bold px-2.5 py-0.5 rounded-full border ${
                      badge.is_earned
                        ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                        : "bg-slate-50 text-slate-600 border-slate-200"
                    }`}
                  >
                    {badge.is_earned ? (
                      <>
                        <CheckCircle2 className="w-3.5 h-3.5" /> Earned
                      </>
                    ) : (
                      <>
                        <Clock className="w-3.5 h-3.5" /> Locked
                      </>
                    )}
                  </span>
                </div>

                <h1 className="text-2xl font-bold text-[#1B2B48] font-serif">{badge.title}</h1>
                <p className="text-sm text-[#827D73] leading-relaxed">{badge.description}</p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-[#EFECE6] text-sm">
              <div className="p-4 rounded-2xl bg-[#FAF8F5] border border-[#EFECE6] space-y-1">
                <p className="text-xs font-bold uppercase tracking-wider text-[#827D73]">
                  Category & Scope
                </p>
                <p className="font-semibold text-[#1B2B48]">{badge.category}</p>
                <p className="text-xs text-[#827D73]">
                  Scope: {badge.evaluation_scope || "LIFETIME"}
                  {badge.evaluation_period ? ` (${badge.evaluation_period})` : ""}
                </p>
              </div>

              <div className="p-4 rounded-2xl bg-[#FAF8F5] border border-[#EFECE6] space-y-1">
                <p className="text-xs font-bold uppercase tracking-wider text-[#827D73]">
                  Eligibility & Status
                </p>
                <p className="font-semibold text-[#1B2B48] flex items-center gap-1.5">
                  <Award className="w-4 h-4 text-[#F5B817]" />
                  Target: {badge.criteria_threshold} {badge.target_unit || ""}
                </p>
                {badge.is_earned && badge.awarded_at ? (
                  <p className="text-xs text-emerald-700 font-semibold">
                    Earned on{" "}
                    {new Date(badge.awarded_at).toLocaleDateString("en-IN", {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    })}
                  </p>
                ) : (
                  <p className="text-xs text-[#827D73]">
                    Progress: {badge.current_value ?? 0} / {badge.criteria_threshold} (
                    {badge.progress_percent ?? 0}%)
                  </p>
                )}
              </div>
            </div>

            {!badge.is_earned && (
              <div className="space-y-1.5">
                <div className="flex justify-between text-xs font-semibold text-[#827D73]">
                  <span>Progress toward unlock</span>
                  <span>{badge.progress_percent ?? 0}%</span>
                </div>
                <div className="h-2.5 w-full rounded-full bg-[#FAF8F5] border border-[#EFECE6] overflow-hidden">
                  <div
                    className="h-full bg-[#F5B817] rounded-full transition-all"
                    style={{ width: `${Math.min(100, Math.max(0, badge.progress_percent ?? 0))}%` }}
                  />
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </VolunteerShell>
  );
}

export default function AchievementDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[#FAF8F5] flex items-center justify-center">
          <Loader2 className="w-8 h-8 animate-spin text-[#F5B817]" />
        </div>
      }
    >
      <AchievementDetailContent />
    </Suspense>
  );
}
