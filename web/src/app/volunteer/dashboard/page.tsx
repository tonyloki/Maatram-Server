"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { apiClient } from "@/lib/api-client";
import { useYearFilter } from "@/lib/year-filter-context";
import {
  VolunteerProfileResponse,
  GamificationSummaryResponse,
  RegistrationListResponse,
  RegistrationResponse,
  EventListResponse,
  EventItem,
} from "@/types";
import { HeroWelcomeBanner } from "@/components/volunteer/dashboard/hero-welcome-banner";
import { ContributionKpiRow } from "@/components/volunteer/dashboard/contribution-kpi-row";
import { UpcomingParticipationCard } from "@/components/volunteer/dashboard/upcoming-participation-card";
import { RecommendedEventsSection } from "@/components/volunteer/dashboard/recommended-events-section";
import { VolunteeringGuideCard } from "@/components/volunteer/dashboard/volunteering-guide-card";
import { ProgressDonutCard } from "@/components/volunteer/dashboard/progress-donut-card";

export default function VolunteerDashboardPage() {
  const { user } = useAuth();
  const { selectedYear } = useYearFilter();
  const [profile, setProfile] = useState<VolunteerProfileResponse | null>(null);
  const [summary, setSummary] = useState<GamificationSummaryResponse | null>(null);
  const [upcomingRegs, setUpcomingRegs] = useState<RegistrationResponse[]>([]);
  const [recommendedEvents, setRecommendedEvents] = useState<EventItem[]>([]);
  const [summaryLoading, setSummaryLoading] = useState<boolean>(true);
  const [regsLoading, setRegsLoading] = useState<boolean>(true);
  const [eventsLoading, setEventsLoading] = useState<boolean>(true);
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestSeqRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);

  const loadDashboardData = useCallback(async () => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;
    const seq = ++requestSeqRef.current;

    setSummaryLoading(true);
    setRegsLoading(true);
    setEventsLoading(true);
    setError(null);
    setEventsError(null);

    // Independent parallel fetches with stale-response & AbortController protection
    const profilePromise = apiClient<VolunteerProfileResponse>("/volunteers/me", {
      signal: controller.signal,
    })
      .then((data) => {
        if (seq === requestSeqRef.current) setProfile(data);
      })
      .catch((err: unknown) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) return;
        setError((prev) => prev || (err instanceof Error ? err.message : "Failed to load profile."));
      });

    const summaryPromise = apiClient<GamificationSummaryResponse>("/gamification/summary", {
      params: { cycle_year: selectedYear },
      signal: controller.signal,
    })
      .then((data) => {
        if (seq === requestSeqRef.current) setSummary(data);
      })
      .catch((err: unknown) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) return;
        setError((prev) => prev || (err instanceof Error ? err.message : "Failed to load summary."));
      })
      .finally(() => {
        if (seq === requestSeqRef.current) setSummaryLoading(false);
      });

    const regsPromise = apiClient<RegistrationListResponse>("/registrations/me", {
      params: { limit: 5, cycle_year: selectedYear },
      signal: controller.signal,
    })
      .then((data) => {
        if (seq === requestSeqRef.current) setUpcomingRegs(data.items || []);
      })
      .catch((err: unknown) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) return;
        setError((prev) => prev || (err instanceof Error ? err.message : "Failed to load registrations."));
      })
      .finally(() => {
        if (seq === requestSeqRef.current) setRegsLoading(false);
      });

    const eventsPromise = apiClient<EventListResponse>("/events", {
      params: { limit: 2, cycle_year: selectedYear },
      signal: controller.signal,
    })
      .then((data) => {
        if (seq === requestSeqRef.current) setRecommendedEvents(data.items || []);
      })
      .catch((err: unknown) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) return;
        setRecommendedEvents([]);
        setEventsError(
          err instanceof Error ? err.message : "Unable to load upcoming opportunities."
        );
      })
      .finally(() => {
        if (seq === requestSeqRef.current) setEventsLoading(false);
      });

    await Promise.allSettled([profilePromise, summaryPromise, regsPromise, eventsPromise]);
  }, [selectedYear]);

  useEffect(() => {
    void loadDashboardData();
    return () => {
      abortControllerRef.current?.abort();
    };
  }, [loadDashboardData]);

  const displayName = profile
    ? `${profile.first_name} ${profile.last_name}`.trim()
    : user?.email?.split("@")[0] || "Volunteer";

  const firstName = profile?.first_name || displayName.split(" ")[0];
  const volunteerCategory = profile?.category || user?.role || "STUDENT";
  const userStatus = user?.status || "APPROVED";

  return (
    <div className="space-y-5 sm:space-y-6 animate-in fade-in-50 duration-300">
      {/* Optional Graceful Error Notification */}
      {error && (
        <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-amber-900 flex items-center justify-between shadow-2xs">
          <div className="flex items-center gap-2.5 text-xs sm:text-sm">
            <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
            <span>Some metrics could not be loaded in real time. Showing cached or offline view.</span>
          </div>
          <button
            onClick={() => void loadDashboardData()}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-white border border-amber-300 text-xs font-bold text-amber-900 hover:bg-amber-100 transition-colors shrink-0"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* 1. Curved Golden Welcome / Hero Banner matching Mentor Reference */}
      <HeroWelcomeBanner
        displayName={firstName}
        category={volunteerCategory}
        status={userStatus}
      />

      {/* 2. Your Contribution at a Glance (4-Metric KPI Row) */}
      <ContributionKpiRow summary={summary} isLoading={summaryLoading} />

      {/* 3. Asymmetric Lower Grid: Left 2/3 (Participation & Opportunities), Right 1/3 (Guide & Progress) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 lg:gap-6 items-start">
        {/* Left 2-Column Span */}
        <div className="lg:col-span-2 space-y-6">
          {/* A. Your Upcoming Participation */}
          <UpcomingParticipationCard
            registrations={upcomingRegs}
            isLoading={regsLoading}
          />

          {/* B. Recently Viewed / Recommended Opportunities */}
          <RecommendedEventsSection
            events={recommendedEvents}
            isLoading={eventsLoading}
            error={eventsError}
            onRetry={() => void loadDashboardData()}
          />
        </div>

        {/* Right 1-Column Span */}
        <div className="lg:col-span-1 space-y-5">
          {/* A. Volunteering Guide */}
          <VolunteeringGuideCard />

          {/* B. Your Progress Donut Card */}
          <ProgressDonutCard
            displayName={firstName}
            summary={summary}
          />
        </div>
      </div>
    </div>
  );
}
