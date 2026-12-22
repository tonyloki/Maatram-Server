"use client";

import React from "react";
import { Calendar } from "lucide-react";
import { useYearFilter } from "@/lib/year-filter-context";

export function GlobalYearSelect({ compact = false }: { compact?: boolean }) {
  const { selectedYear, availableYears, isUpdating, setSelectedYear } = useYearFilter();

  return (
    <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-white border border-[#EFECE6] text-xs font-bold text-[#1B2B48] shadow-2xs hover:border-[#F5B817] transition-colors cursor-pointer">
      <Calendar className="w-3.5 h-3.5 text-[#F5B817] shrink-0" />
      {!compact && <span className="text-[#827D73] font-semibold hidden sm:inline">Year:</span>}
      <select
        aria-label="Global Year Filter"
        value={selectedYear}
        disabled={isUpdating}
        onChange={(e) => void setSelectedYear(Number(e.target.value))}
        className="bg-transparent text-xs font-bold text-[#1B2B48] focus:outline-none cursor-pointer"
      >
        {availableYears.map((yr) => (
          <option key={yr} value={yr}>
            {yr}
          </option>
        ))}
      </select>
    </label>
  );
}
