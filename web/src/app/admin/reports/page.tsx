"use client";

import { usePageLoad } from "@/lib/use-page-load";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Download,
  FileSpreadsheet,
  Filter,
  Loader2,
  RefreshCw,
  RotateCcw,
  Users,
} from "lucide-react";
import { apiClient, apiDownload, ApiError } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";

type ReportTypeKey =
  | "STUDENT_CONTRIBUTIONS"
  | "ALUMNI_CONTRIBUTIONS"
  | "ALUMNI_CONSISTENCY"
  | "INACTIVE_VOLUNTEERS"
  | "INTERVIEW_AVAILABILITY"
  | "ORGANISATION_CONTRIBUTIONS";

interface StudentContributionItem {
  volunteer_id: string;
  student_name: string;
  college_name: string;
  department: string;
  batch_year: number | null;
  maatram_reg_number: string | null;
  events_attended: number;
  hours_credited: string;
  points_earned: string;
}

interface AlumniContributionItem {
  volunteer_id: string;
  alumni_name: string;
  graduation_batch: number | null;
  employer: string | null;
  designation: string | null;
  events_attended: number;
  hours_credited: string;
  points_earned: string;
}

interface AlumniConsistencyItem {
  volunteer_id: string;
  alumni_name: string;
  graduation_batch: number | null;
  employer: string | null;
  yearly_metrics: { year: number; events_attended: number; hours_credited: string }[];
  years_active_count: number;
  is_consistent: boolean;
}

interface InactiveVolunteerItem {
  volunteer_id: string;
  name: string;
  email: string;
  category: string;
  registration_date: string;
  last_activity_date: string | null;
  days_inactive: number;
}

interface InterviewAvailabilityItem {
  volunteer_id: string;
  name: string;
  category: string;
  employer: string | null;
  designation: string | null;
  skills: string[];
  experience_years: number | null;
  phone_number: string;
  email: string;
  is_contact_masked: boolean;
}

interface OrganisationContributionItem {
  organisation_name: string;
  volunteer_count: number;
  total_events_attended: number;
  total_hours_credited: string;
  total_points_earned: string;
}

interface PaginatedReportEnvelope<T> {
  items: T[];
  total: number;
  page: number;
  limit: number;
  total_pages: number;
  threshold_days?: number;
}

interface ReportExportResponse {
  export_id: string;
  report_type: string;
  status: "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED" | string;
  record_count: number;
  error_message: string | null;
  download_url: string | null;
  created_at: string;
  expires_at: string;
}

interface ReportMeta {
  key: ReportTypeKey;
  title: string;
  description: string;
  endpoint: string;
  supportsDateRange: boolean;
  supportsThresholdDays: boolean;
}

const REPORT_CATALOGUE: ReportMeta[] = [
  {
    key: "STUDENT_CONTRIBUTIONS",
    title: "Student Contributions",
    description: "Verified events, credited hours, and points earned by student volunteers.",
    endpoint: "/admin/reports/student-contributions",
    supportsDateRange: true,
    supportsThresholdDays: false,
  },
  {
    key: "ALUMNI_CONTRIBUTIONS",
    title: "Alumni Contributions",
    description: "Verified events, credited hours, employer, and points earned by alumni.",
    endpoint: "/admin/reports/alumni-contributions",
    supportsDateRange: true,
    supportsThresholdDays: false,
  },
  {
    key: "ALUMNI_CONSISTENCY",
    title: "Alumni Consistency",
    description: "Multi-year volunteering consistency across calendar years for alumni.",
    endpoint: "/admin/reports/alumni-consistency",
    supportsDateRange: false,
    supportsThresholdDays: false,
  },
  {
    key: "INACTIVE_VOLUNTEERS",
    title: "Inactive Volunteers",
    description: "Volunteers with zero recorded attendance within the configured threshold.",
    endpoint: "/admin/reports/inactive-volunteers",
    supportsDateRange: false,
    supportsThresholdDays: true,
  },
  {
    key: "INTERVIEW_AVAILABILITY",
    title: "Interview Availability",
    description: "Alumni & corporate panelists available for mock interviews (consent-masked).",
    endpoint: "/admin/reports/interview-availability",
    supportsDateRange: false,
    supportsThresholdDays: false,
  },
  {
    key: "ORGANISATION_CONTRIBUTIONS",
    title: "Organisation Contributions",
    description: "Aggregated volunteer count, events, hours, and points grouped by employer.",
    endpoint: "/admin/reports/organisation-contributions",
    supportsDateRange: true,
    supportsThresholdDays: false,
  },
];

const MAX_EXPORT_POLLS = 60;
const EXPORT_POLL_INTERVAL_MS = 2000;

export default function AdminReportsPage() {
  const { user, isAuthenticated, isLoading: isAuthLoading } = useAuth();
  const isAdminReady =
    !isAuthLoading &&
    isAuthenticated &&
    (user?.role === "ADMIN" || user?.role === "SUPER_ADMIN");

  const [selectedKey, setSelectedKey] = useState<ReportTypeKey>("STUDENT_CONTRIBUTIONS");
  const [calendarYear, setCalendarYear] = useState<string>("ALL");
  const [startDate, setStartDate] = useState<string>("");
  const [endDate, setEndDate] = useState<string>("");
  const [thresholdDays, setThresholdDays] = useState<number>(90);
  const [filterError, setFilterError] = useState<string | null>(null);

  const [page, setPage] = useState<number>(1);
  const [reportData, setReportData] = useState<PaginatedReportEnvelope<unknown> | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [exportJob, setExportJob] = useState<ReportExportResponse | null>(null);
  const [isSubmittingExport, setIsSubmittingExport] = useState<boolean>(false);
  const [isDownloading, setIsDownloading] = useState<boolean>(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const reportSeqRef = useRef(0);
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const pollCountRef = useRef(0);

  const activeMeta = REPORT_CATALOGUE.find((r) => r.key === selectedKey) ?? REPORT_CATALOGUE[0];

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const buildFilterParams = useCallback((): Record<string, string | number> | null => {
    if (activeMeta.supportsDateRange) {
      if (startDate && endDate && startDate > endDate) {
        setFilterError("Start date must be on or before End date.");
        return null;
      }
      setFilterError(null);
      const p: Record<string, string | number> = {};
      if (startDate) p.start_date = `${startDate}T00:00:00+05:30`;
      if (endDate) p.end_date = `${endDate}T23:59:59+05:30`;
      return p;
    }
    if (activeMeta.supportsThresholdDays) {
      if (!Number.isFinite(thresholdDays) || thresholdDays < 1) {
        setFilterError("Inactivity threshold must be at least 1 day.");
        return null;
      }
      setFilterError(null);
      return { threshold_days: Math.floor(thresholdDays) };
    }
    setFilterError(null);
    return {};
  }, [activeMeta, startDate, endDate, thresholdDays]);

  const fetchReport = useCallback(
    async (targetPage: number) => {
      const filterParams = buildFilterParams();
      if (filterParams === null) {
        setIsLoading(false);
        return;
      }

      const seq = ++reportSeqRef.current;

      setIsLoading(true);
      setLoadError(null);

      try {
        const res = await apiClient<PaginatedReportEnvelope<unknown>>(activeMeta.endpoint, {
          params: { page: targetPage, limit: 20, ...filterParams },
        });
        if (seq === reportSeqRef.current) {
          setReportData(res);
          setPage(res.page);
        }
      } catch (err: unknown) {
        if (seq !== reportSeqRef.current) {
          return;
        }
        setLoadError(
          err instanceof ApiError ? err.message : "Failed to load report data from backend."
        );
      } finally {
        if (seq === reportSeqRef.current) {
          setIsLoading(false);
        }
      }
    },
    [activeMeta.endpoint, buildFilterParams]
  );

  const loadFirstPage = useCallback(() => fetchReport(1), [fetchReport]);
  usePageLoad(loadFirstPage, isAdminReady);

  const pollExportStatus = useCallback(
    async (exportId: string) => {
      try {
        const latest = await apiClient<ReportExportResponse>(`/reports/exports/${exportId}`, {
          skipRetry: true,
        });
        setExportJob(latest);
        if (latest.status === "COMPLETED" || latest.status === "FAILED") {
          stopPolling();
        }
      } catch (err: unknown) {
        setExportError(
          err instanceof ApiError ? err.message : "Unable to check export job status."
        );
        stopPolling();
      }
    },
    [stopPolling]
  );

  useEffect(() => {
    if (!exportJob || (exportJob.status !== "PENDING" && exportJob.status !== "PROCESSING")) {
      stopPolling();
      return;
    }

    pollCountRef.current = 0;
    const runTick = () => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      pollCountRef.current += 1;
      if (pollCountRef.current > MAX_EXPORT_POLLS) {
        stopPolling();
        setExportError("Export status polling timed out. Click Refresh Status to check again.");
        return;
      }
      void pollExportStatus(exportJob.export_id);
    };

    pollTimerRef.current = setInterval(runTick, EXPORT_POLL_INTERVAL_MS);
    const onFocusOrVisible = () => {
      if (document.visibilityState === "visible") {
        void pollExportStatus(exportJob.export_id);
      }
    };
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);

    return () => {
      stopPolling();
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
    };
  }, [exportJob, pollExportStatus, stopPolling]);

  const handleYearChange = (val: string) => {
    setCalendarYear(val);
    if (val === "ALL") {
      setStartDate("");
      setEndDate("");
    } else {
      setStartDate(`${val}-01-01`);
      setEndDate(`${val}-12-31`);
    }
  };

  const handleSelectReport = (key: ReportTypeKey) => {
    if (key === selectedKey) return;
    setSelectedKey(key);
    setReportData(null);
    setIsLoading(true);
    setLoadError(null);
    setPage(1);
    setExportJob(null);
    setExportError(null);
    setFilterError(null);
  };

  const isExportInFlight =
    isSubmittingExport ||
    exportJob?.status === "PENDING" ||
    exportJob?.status === "PROCESSING";

  const handleTriggerExport = async () => {
    if (isExportInFlight) return;
    const filterParams = buildFilterParams();
    if (filterParams === null) return;

    setIsSubmittingExport(true);
    setExportError(null);
    try {
      const created = await apiClient<ReportExportResponse>("/reports/export", {
        method: "POST",
        body: JSON.stringify({
          report_type: selectedKey,
          parameters: filterParams,
        }),
      });
      setExportJob(created);
    } catch (err: unknown) {
      setExportError(
        err instanceof ApiError ? err.message : "Failed to enqueue Excel export job."
      );
    } finally {
      setIsSubmittingExport(false);
    }
  };

  const handleRetryExport = async () => {
    if (!exportJob || isSubmittingExport) return;
    setIsSubmittingExport(true);
    setExportError(null);
    try {
      const retried = await apiClient<ReportExportResponse>(
        `/reports/exports/${exportJob.export_id}/retry`,
        { method: "POST" }
      );
      setExportJob(retried);
    } catch (err: unknown) {
      setExportError(
        err instanceof ApiError ? err.message : "Failed to retry Excel export job."
      );
    } finally {
      setIsSubmittingExport(false);
    }
  };

  const handleDownloadExport = async () => {
    if (!exportJob || exportJob.status !== "COMPLETED" || isDownloading) return;
    setIsDownloading(true);
    setExportError(null);
    try {
      const { blob, filename } = await apiDownload(
        `/reports/exports/${exportJob.export_id}/download`
      );
      const blobUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(blobUrl);
    } catch (err: unknown) {
      setExportError(
        err instanceof ApiError ? err.message : "Failed to download Excel workbook."
      );
    } finally {
      setIsDownloading(false);
    }
  };

  const items = reportData?.items ?? [];

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#1B2B48] font-serif tracking-tight">
            Reports &amp; Exports
          </h1>
          <p className="text-sm text-[#827D73] mt-1">
            Canonical PostgreSQL contribution reports and asynchronous Excel (.xlsx) exports.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => void fetchReport(page)}
            disabled={isLoading}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-white border border-[#EFECE6] text-xs font-bold text-[#1B2B48] hover:bg-[#FAF8F5] disabled:opacity-50 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </button>

          <button
            type="button"
            onClick={() => void handleTriggerExport()}
            disabled={isExportInFlight || !!filterError}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#F5B817] hover:bg-[#E5A800] text-[#1B2B48] text-xs font-bold shadow-xs disabled:opacity-50 transition-colors cursor-pointer"
          >
            {isExportInFlight ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <FileSpreadsheet className="w-4 h-4" />
            )}
            <span>{isExportInFlight ? "Exporting..." : "Export Excel (.xlsx)"}</span>
          </button>
        </div>
      </div>

      {/* Report Category Selector */}
      <div
        role="tablist"
        aria-label="Report categories"
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3"
      >
        {REPORT_CATALOGUE.map((meta) => {
          const active = meta.key === selectedKey;
          return (
            <button
              key={meta.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => handleSelectReport(meta.key)}
              className={`text-left p-4 rounded-2xl border transition-colors cursor-pointer ${
                active
                  ? "bg-white border-[#F5B817] ring-1 ring-[#F5B817] shadow-xs"
                  : "bg-white border-[#EFECE6] hover:border-[#D6D1C7]"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-[#1B2B48]">{meta.title}</span>
                {active && (
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#FFF8E7] text-[#946C00] border border-[#F5B817]/40">
                    Active
                  </span>
                )}
              </div>
              <p className="text-xs text-[#827D73] mt-1 line-clamp-2">{meta.description}</p>
            </button>
          );
        })}
      </div>

      {/* Filters & Summary Strip */}
      <div className="bg-white border border-[#EFECE6] rounded-2xl p-4 sm:p-5 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
          <div className="flex flex-wrap items-end gap-3">
            <div className="flex items-center gap-1.5 text-xs font-bold text-[#1B2B48] self-center mr-1">
              <Filter className="w-3.5 h-3.5 text-[#F5B817]" />
              <span>Filters:</span>
            </div>

            {activeMeta.supportsDateRange && (
              <>
                <div>
                  <label className="block text-[11px] font-semibold text-[#827D73] mb-1">
                    Calendar Year
                  </label>
                  <select
                    aria-label="Calendar Year"
                    value={calendarYear}
                    onChange={(e) => handleYearChange(e.target.value)}
                    className="px-3 py-1.5 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] text-xs font-semibold text-[#1B2B48]"
                  >
                    <option value="ALL">All Years</option>
                    <option value="2026">2026</option>
                    <option value="2025">2025</option>
                    <option value="2024">2024</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#827D73] mb-1">
                    Start Date
                  </label>
                  <input
                    type="date"
                    aria-label="Start Date"
                    value={startDate}
                    onChange={(e) => {
                      setCalendarYear("ALL");
                      setStartDate(e.target.value);
                    }}
                    className="px-3 py-1.5 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] text-xs text-[#1B2B48]"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#827D73] mb-1">
                    End Date
                  </label>
                  <input
                    type="date"
                    aria-label="End Date"
                    value={endDate}
                    onChange={(e) => {
                      setCalendarYear("ALL");
                      setEndDate(e.target.value);
                    }}
                    className="px-3 py-1.5 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] text-xs text-[#1B2B48]"
                  />
                </div>
              </>
            )}

            {activeMeta.supportsThresholdDays && (
              <div>
                <label className="block text-[11px] font-semibold text-[#827D73] mb-1">
                  Inactivity Threshold (Days)
                </label>
                <input
                  type="number"
                  min={1}
                  aria-label="Inactivity Threshold Days"
                  value={thresholdDays}
                  onChange={(e) => setThresholdDays(Number(e.target.value))}
                  className="w-28 px-3 py-1.5 rounded-xl border border-[#EFECE6] bg-[#FAF8F5] text-xs font-semibold text-[#1B2B48]"
                />
              </div>
            )}

            {!activeMeta.supportsDateRange && !activeMeta.supportsThresholdDays && (
              <p className="text-xs text-[#827D73]">
                This report evaluates current canonical records across all years (no date filter).
              </p>
            )}

            <button
              type="button"
              onClick={() => void fetchReport(1)}
              className="px-3.5 py-1.5 rounded-xl bg-[#1B2B48] text-white text-xs font-bold hover:bg-[#243656] transition-colors cursor-pointer"
            >
              Generate / View
            </button>
          </div>

          <div className="flex items-center gap-2 text-xs text-[#827D73]">
            <Users className="w-4 h-4 text-[#1B2B48]" />
            <span>
              Total Records:{" "}
              <strong className="text-[#1B2B48]">
                {!isAdminReady || isLoading ? "—" : (reportData?.total ?? 0)}
              </strong>
            </span>
          </div>
        </div>

        {filterError && (
          <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-800 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{filterError}</span>
          </div>
        )}
      </div>

      {/* Async Export Status Banner */}
      {(exportJob || exportError) && (
        <div
          aria-live="polite"
          className="bg-white border border-[#EFECE6] rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
        >
          <div className="flex items-start gap-3">
            {exportJob?.status === "COMPLETED" ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
            ) : exportJob?.status === "FAILED" || exportError ? (
              <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
            ) : (
              <Clock className="w-5 h-5 text-[#D97706] shrink-0 mt-0.5" />
            )}
            <div>
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold text-[#1B2B48]">
                  Excel Export ({exportJob?.report_type ?? selectedKey})
                </span>
                {exportJob && (
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                      exportJob.status === "COMPLETED"
                        ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                        : exportJob.status === "FAILED"
                        ? "bg-red-50 text-red-700 border border-red-200"
                        : "bg-amber-50 text-amber-800 border border-amber-200"
                    }`}
                  >
                    {exportJob.status}
                  </span>
                )}
              </div>
              <p className="text-xs text-[#827D73] mt-0.5">
                {exportError ||
                  exportJob?.error_message ||
                  (exportJob?.status === "COMPLETED"
                    ? `Ready for authenticated download (${exportJob.record_count} rows).`
                    : "Generating sanitized Excel workbook in background worker...")}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {(exportJob?.status === "PENDING" || exportJob?.status === "PROCESSING") && (
              <button
                type="button"
                onClick={() => void pollExportStatus(exportJob.export_id)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#EFECE6] text-xs font-semibold text-[#1B2B48] hover:bg-[#FAF8F5]"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh Status
              </button>
            )}
            {exportJob?.status === "FAILED" && (
              <button
                type="button"
                onClick={() => void handleRetryExport()}
                disabled={isSubmittingExport}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-[#1B2B48] text-white text-xs font-bold hover:bg-[#243656] cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Retry Export
              </button>
            )}
            {exportJob?.status === "COMPLETED" && (
              <button
                type="button"
                onClick={() => void handleDownloadExport()}
                disabled={isDownloading}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl bg-[#F5B817] hover:bg-[#E5A800] text-[#1B2B48] text-xs font-bold cursor-pointer"
              >
                {isDownloading ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Download className="w-3.5 h-3.5" />
                )}
                Download .xlsx
              </button>
            )}
          </div>
        </div>
      )}

      {/* Report Data Table */}
      <div className="bg-white border border-[#EFECE6] rounded-2xl overflow-hidden">
        {!isAdminReady || isLoading ? (
          <div className="p-8 space-y-3">
            {[1, 2, 3, 4].map((n) => (
              <div key={n} className="h-10 bg-[#FAF8F5] rounded-xl animate-pulse" />
            ))}
          </div>
        ) : loadError ? (
          <div className="p-10 text-center space-y-3">
            <AlertCircle className="w-8 h-8 text-red-500 mx-auto" />
            <p className="text-sm font-bold text-[#1B2B48]">Unable to load report</p>
            <p className="text-xs text-[#827D73] max-w-md mx-auto">{loadError}</p>
            <button
              type="button"
              onClick={() => void fetchReport(page)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#1B2B48] text-white text-xs font-bold"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Retry
            </button>
          </div>
        ) : items.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <FileSpreadsheet className="w-8 h-8 text-[#827D73] mx-auto" />
            <p className="text-sm font-bold text-[#1B2B48]">No matching records found</p>
            <p className="text-xs text-[#827D73]">
              Adjust your filters or check back once volunteers complete qualifying activities.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <ReportTable selectedKey={selectedKey} items={items} />
          </div>
        )}

        {/* Pagination Footer */}
        {reportData && reportData.total > 0 && (
          <div className="px-4 py-3 border-t border-[#EFECE6] flex items-center justify-between text-xs text-[#827D73]">
            <span>
              Page <strong className="text-[#1B2B48]">{reportData.page}</strong> of{" "}
              <strong className="text-[#1B2B48]">{reportData.total_pages}</strong>
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1 || isLoading}
                onClick={() => void fetchReport(page - 1)}
                className="px-3 py-1 rounded-lg border border-[#EFECE6] text-[#1B2B48] font-semibold disabled:opacity-40 hover:bg-[#FAF8F5]"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= reportData.total_pages || isLoading}
                onClick={() => void fetchReport(page + 1)}
                className="px-3 py-1 rounded-lg border border-[#EFECE6] text-[#1B2B48] font-semibold disabled:opacity-40 hover:bg-[#FAF8F5]"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function ReportTable({ selectedKey, items }: { selectedKey: ReportTypeKey; items: unknown[] }) {
  if (selectedKey === "STUDENT_CONTRIBUTIONS") {
    const rows = items as StudentContributionItem[];
    return (
      <table className="w-full text-left border-collapse text-xs">
        <thead className="bg-[#FAF8F5] text-[#827D73] border-b border-[#EFECE6]">
          <tr>
            <th className="py-3 px-4 font-bold">Student Name</th>
            <th className="py-3 px-4 font-bold">College</th>
            <th className="py-3 px-4 font-bold">Department</th>
            <th className="py-3 px-4 font-bold">Batch</th>
            <th className="py-3 px-4 font-bold">Maatram Reg #</th>
            <th className="py-3 px-4 font-bold text-right">Events</th>
            <th className="py-3 px-4 font-bold text-right">Hours</th>
            <th className="py-3 px-4 font-bold text-right">Points</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#EFECE6] text-[#1B2B48]">
          {rows.map((r) => (
            <tr key={r.volunteer_id} className="hover:bg-[#FAF8F5]/60">
              <td className="py-3 px-4 font-semibold">{r.student_name}</td>
              <td className="py-3 px-4">{r.college_name}</td>
              <td className="py-3 px-4">{r.department}</td>
              <td className="py-3 px-4">{r.batch_year ?? "—"}</td>
              <td className="py-3 px-4">{r.maatram_reg_number ?? "—"}</td>
              <td className="py-3 px-4 text-right">{r.events_attended}</td>
              <td className="py-3 px-4 text-right">{r.hours_credited}</td>
              <td className="py-3 px-4 text-right font-bold">{r.points_earned}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  if (selectedKey === "ALUMNI_CONTRIBUTIONS") {
    const rows = items as AlumniContributionItem[];
    return (
      <table className="w-full text-left border-collapse text-xs">
        <thead className="bg-[#FAF8F5] text-[#827D73] border-b border-[#EFECE6]">
          <tr>
            <th className="py-3 px-4 font-bold">Alumni Name</th>
            <th className="py-3 px-4 font-bold">Batch</th>
            <th className="py-3 px-4 font-bold">Employer</th>
            <th className="py-3 px-4 font-bold">Designation</th>
            <th className="py-3 px-4 font-bold text-right">Events</th>
            <th className="py-3 px-4 font-bold text-right">Hours</th>
            <th className="py-3 px-4 font-bold text-right">Points</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#EFECE6] text-[#1B2B48]">
          {rows.map((r) => (
            <tr key={r.volunteer_id} className="hover:bg-[#FAF8F5]/60">
              <td className="py-3 px-4 font-semibold">{r.alumni_name}</td>
              <td className="py-3 px-4">{r.graduation_batch ?? "—"}</td>
              <td className="py-3 px-4">{r.employer ?? "—"}</td>
              <td className="py-3 px-4">{r.designation ?? "—"}</td>
              <td className="py-3 px-4 text-right">{r.events_attended}</td>
              <td className="py-3 px-4 text-right">{r.hours_credited}</td>
              <td className="py-3 px-4 text-right font-bold">{r.points_earned}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  if (selectedKey === "ALUMNI_CONSISTENCY") {
    const rows = items as AlumniConsistencyItem[];
    return (
      <table className="w-full text-left border-collapse text-xs">
        <thead className="bg-[#FAF8F5] text-[#827D73] border-b border-[#EFECE6]">
          <tr>
            <th className="py-3 px-4 font-bold">Alumni Name</th>
            <th className="py-3 px-4 font-bold">Batch</th>
            <th className="py-3 px-4 font-bold">Employer</th>
            <th className="py-3 px-4 font-bold text-right">Years Active</th>
            <th className="py-3 px-4 font-bold">Consistent</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#EFECE6] text-[#1B2B48]">
          {rows.map((r) => (
            <tr key={r.volunteer_id} className="hover:bg-[#FAF8F5]/60">
              <td className="py-3 px-4 font-semibold">{r.alumni_name}</td>
              <td className="py-3 px-4">{r.graduation_batch ?? "—"}</td>
              <td className="py-3 px-4">{r.employer ?? "—"}</td>
              <td className="py-3 px-4 text-right">{r.years_active_count}</td>
              <td className="py-3 px-4 font-bold">
                {r.is_consistent ? "Consistent" : "Intermittent"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  if (selectedKey === "INACTIVE_VOLUNTEERS") {
    const rows = items as InactiveVolunteerItem[];
    return (
      <table className="w-full text-left border-collapse text-xs">
        <thead className="bg-[#FAF8F5] text-[#827D73] border-b border-[#EFECE6]">
          <tr>
            <th className="py-3 px-4 font-bold">Name</th>
            <th className="py-3 px-4 font-bold">Email</th>
            <th className="py-3 px-4 font-bold">Category</th>
            <th className="py-3 px-4 font-bold">Last Activity</th>
            <th className="py-3 px-4 font-bold text-right">Days Inactive</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#EFECE6] text-[#1B2B48]">
          {rows.map((r) => (
            <tr key={r.volunteer_id} className="hover:bg-[#FAF8F5]/60">
              <td className="py-3 px-4 font-semibold">{r.name}</td>
              <td className="py-3 px-4">{r.email}</td>
              <td className="py-3 px-4">{r.category}</td>
              <td className="py-3 px-4">
                {r.last_activity_date
                  ? new Date(r.last_activity_date).toLocaleDateString("en-IN")
                  : "Never"}
              </td>
              <td className="py-3 px-4 text-right font-bold">{r.days_inactive}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  if (selectedKey === "INTERVIEW_AVAILABILITY") {
    const rows = items as InterviewAvailabilityItem[];
    return (
      <table className="w-full text-left border-collapse text-xs">
        <thead className="bg-[#FAF8F5] text-[#827D73] border-b border-[#EFECE6]">
          <tr>
            <th className="py-3 px-4 font-bold">Name</th>
            <th className="py-3 px-4 font-bold">Category</th>
            <th className="py-3 px-4 font-bold">Employer</th>
            <th className="py-3 px-4 font-bold">Skills</th>
            <th className="py-3 px-4 font-bold">Phone</th>
            <th className="py-3 px-4 font-bold">Email</th>
            <th className="py-3 px-4 font-bold">Masked</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#EFECE6] text-[#1B2B48]">
          {rows.map((r) => (
            <tr key={r.volunteer_id} className="hover:bg-[#FAF8F5]/60">
              <td className="py-3 px-4 font-semibold">{r.name}</td>
              <td className="py-3 px-4">{r.category}</td>
              <td className="py-3 px-4">{r.employer ?? "—"}</td>
              <td className="py-3 px-4">{(r.skills ?? []).join(", ") || "—"}</td>
              <td className="py-3 px-4">{r.phone_number}</td>
              <td className="py-3 px-4">{r.email}</td>
              <td className="py-3 px-4">{r.is_contact_masked ? "Yes" : "No"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  const rows = items as OrganisationContributionItem[];
  return (
    <table className="w-full text-left border-collapse text-xs">
      <thead className="bg-[#FAF8F5] text-[#827D73] border-b border-[#EFECE6]">
        <tr>
          <th className="py-3 px-4 font-bold">Organisation</th>
          <th className="py-3 px-4 font-bold text-right">Volunteers</th>
          <th className="py-3 px-4 font-bold text-right">Events Attended</th>
          <th className="py-3 px-4 font-bold text-right">Hours Credited</th>
          <th className="py-3 px-4 font-bold text-right">Points Earned</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[#EFECE6] text-[#1B2B48]">
        {rows.map((r) => (
          <tr key={r.organisation_name} className="hover:bg-[#FAF8F5]/60">
            <td className="py-3 px-4 font-semibold">{r.organisation_name}</td>
            <td className="py-3 px-4 text-right">{r.volunteer_count}</td>
            <td className="py-3 px-4 text-right">{r.total_events_attended}</td>
            <td className="py-3 px-4 text-right">{r.total_hours_credited}</td>
            <td className="py-3 px-4 text-right font-bold">{r.total_points_earned}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
