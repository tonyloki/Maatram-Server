"use client";

import { useEffect } from "react";

/** Discard superseded loads before dispatch, including React's extra development mount. */
export function usePageLoad(load: () => Promise<unknown>, enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    queueMicrotask(() => {
      if (active) void load();
    });
    return () => {
      active = false;
    };
  }, [enabled, load]);
}
