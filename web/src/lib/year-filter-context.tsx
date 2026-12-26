"use client";

import React, { createContext, useCallback, useContext, useState } from "react";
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

export function YearFilterProvider({ children }: { children: React.ReactNode }) {
  const { user, isAuthenticated } = useAuth();
  const currentYear = new Date().getFullYear();
  const availableYears = [currentYear - 2, currentYear - 1, currentYear, currentYear + 1];
  const preference = isAuthenticated ? user?.preferred_cycle_year : null;
  const identity = isAuthenticated ? user?.id : undefined;
  const [selection, setSelection] = useState<{ owner?: string; year: number } | null>(null);
  const selectedYear = selection && selection.owner === identity
    ? selection.year
    : preference && preference >= 2020 ? preference : currentYear;
  const [isUpdating, setIsUpdating] = useState(false);

  const setSelectedYear = useCallback(
    async (year: number) => {
      setSelection({ owner: identity, year });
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
    [identity, isAuthenticated]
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
