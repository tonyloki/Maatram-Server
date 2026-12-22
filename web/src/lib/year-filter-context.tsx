"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiClient } from "./api-client";
import { useAuth } from "./auth-context";
import { UserMeResponse } from "@/types";

interface YearFilterContextValue {
  selectedYear: number;
  availableYears: number[];
  isUpdating: boolean;
  setSelectedYear: (year: number) => Promise<void>;
}

const YearFilterContext = createContext<YearFilterContextValue | undefined>(undefined);

const DEFAULT_YEAR = 2026;

export function YearFilterProvider({ children }: { children: React.ReactNode }) {
  const { user, isAuthenticated } = useAuth();
  const [currentYear, setCurrentYear] = useState<number>(DEFAULT_YEAR);
  const availableYears = [currentYear - 2, currentYear - 1, currentYear, currentYear + 1];
  const [selectedYear, setSelectedYearState] = useState<number>(DEFAULT_YEAR);
  const [isUpdating, setIsUpdating] = useState(false);

  // Sync per-user persisted preference whenever the authenticated user changes
  useEffect(() => {
    const resolvedCurrent = new Date().getFullYear();
    setCurrentYear(resolvedCurrent);
    if (!isAuthenticated || !user) {
      setSelectedYearState(resolvedCurrent);
      return;
    }
    if (user.preferred_cycle_year && user.preferred_cycle_year >= 2020) {
      setSelectedYearState(user.preferred_cycle_year);
    } else {
      setSelectedYearState(resolvedCurrent);
    }
  }, [isAuthenticated, user?.id, user?.preferred_cycle_year, user]);

  const setSelectedYear = useCallback(
    async (year: number) => {
      setSelectedYearState(year);
      if (!isAuthenticated) return;
      setIsUpdating(true);
      try {
        await apiClient.patch<UserMeResponse>("/users/me/year-filter", {
          cycle_year: year,
        });
      } catch {
        // Keep optimistic local selection even if offline
      } finally {
        setIsUpdating(false);
      }
    },
    [isAuthenticated]
  );

  return (
    <YearFilterContext.Provider
      value={{
        selectedYear,
        availableYears,
        isUpdating,
        setSelectedYear,
      }}
    >
      {children}
    </YearFilterContext.Provider>
  );
}

export function useYearFilter(): YearFilterContextValue {
  const ctx = useContext(YearFilterContext);
  if (!ctx) {
    throw new Error("useYearFilter must be used within a YearFilterProvider");
  }
  return ctx;
}
