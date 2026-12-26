"use client";

import Image from "next/image";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import { Award, Sparkles, X, ArrowRight } from "lucide-react";
import { apiClient } from "@/lib/api-client";
import { AchievementBadge, NotificationItem, NotificationListResponse } from "@/types";

interface UnlockedPopupItem {
  notification: NotificationItem;
  badgeId: string;
  badge: AchievementBadge | null;
}

function resolveBadgeAssetSrc(iconUrl?: string): string {
  const file = (iconUrl || "").split("/").pop() || "";
  if (file.endsWith(".png")) {
    return `/assets/badges/${file}`;
  }
  return "/assets/badges/01_first_spark_starter.png";
}

function extractBadgeId(actionUrl?: string | null): string | null {
  if (!actionUrl) return null;
  const match = actionUrl.match(/\/achievements\/([0-9a-fA-F-]{8,})/);
  return match ? match[1] : null;
}

export function BadgeUnlockPopup({
  isAuthenticated,
  userRole,
}: {
  isAuthenticated: boolean;
  userRole?: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [queue, setQueue] = useState<UnlockedPopupItem[]>([]);
  const seenIdsRef = useRef<Set<string>>(new Set());
  const isFetchingRef = useRef(false);

  const checkForNewBadges = useCallback(async () => {
    if (!isAuthenticated || userRole !== "VOLUNTEER" || isFetchingRef.current) return;
    isFetchingRef.current = true;
    try {
      const res = await apiClient<NotificationListResponse>("/notifications/me", {
        params: { page: 1, limit: 15 },
      });
      const unreadBadgeNotifs = (res.items || []).filter(
        (n) =>
          !n.is_read &&
          (n.type === "ACHIEVEMENT_UNLOCKED" || n.action_url?.startsWith("/achievements/")) &&
          !seenIdsRef.current.has(n.id)
      );

      if (unreadBadgeNotifs.length === 0) return;

      const items: UnlockedPopupItem[] = await Promise.all(
        unreadBadgeNotifs.map(async (notif) => {
          seenIdsRef.current.add(notif.id);
          const badgeId = extractBadgeId(notif.action_url) || "";
          let badge: AchievementBadge | null = null;
          if (badgeId) {
            try {
              badge = await apiClient<AchievementBadge>(`/gamification/achievements/${badgeId}`);
            } catch {
              badge = null;
            }
          }
          return { notification: notif, badgeId, badge };
        })
      );

      setQueue((prev) => [...prev, ...items.filter((i) => i.badgeId)]);
    } catch {
      // Non-critical background check
    } finally {
      isFetchingRef.current = false;
    }
  }, [isAuthenticated, userRole]);

  useEffect(() => {
    void checkForNewBadges();
  }, [checkForNewBadges, pathname]);

  useEffect(() => {
    if (!isAuthenticated || userRole !== "VOLUNTEER") return;
    const interval = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      void checkForNewBadges();
    }, 30000);
    const onFocus = () => void checkForNewBadges();
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void checkForNewBadges();
      }
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(interval);
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [isAuthenticated, userRole, checkForNewBadges]);

  const current = queue[0];
  if (!current) return null;

  const markReadAndAdvance = async () => {
    const id = current.notification.id;
    setQueue((prev) => prev.slice(1));
    try {
      await apiClient(`/notifications/${id}/read`, { method: "PATCH" });
    } catch {
      // Ignore read errors
    }
  };

  const handleViewBadge = async () => {
    const badgeId = current.badgeId;
    await markReadAndAdvance();
    router.push(`/achievements/${badgeId}`);
  };

  const title = current.badge?.title || current.notification.title.replace(/^Badge Unlocked:\s*/i, "");
  const tier = current.badge?.tier || "ACHIEVEMENT";
  const description = current.badge?.description || current.notification.message;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#1B2B48]/50 backdrop-blur-xs p-4 animate-in fade-in duration-200"
      role="dialog"
      aria-modal="true"
      aria-labelledby="badge-unlock-title"
    >
      <div className="relative w-full max-w-md rounded-3xl bg-[#FAF8F5] border-2 border-[#F5B817] shadow-2xl p-6 sm:p-8 text-center space-y-5">
        <button
          type="button"
          onClick={() => void markReadAndAdvance()}
          aria-label="Close badge popup"
          className="absolute top-4 right-4 p-2 rounded-full text-[#827D73] hover:text-[#1B2B48] hover:bg-white transition-colors"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#FEF3C7] text-[#92400E] text-xs font-bold uppercase tracking-wider">
          <Sparkles className="w-3.5 h-3.5 text-[#F5B817]" />
          Badge Unlocked!
          {queue.length > 1 ? ` (${queue.length} waiting)` : ""}
        </div>

        <div className="relative mx-auto w-32 h-32 rounded-3xl bg-white border border-[#EFECE6] shadow-md flex items-center justify-center p-3">
          <div className="absolute inset-0 rounded-3xl bg-[#F5B817]/15 blur-xl -z-10" />
          <Image
            width={160}
            height={160}
            unoptimized
            src={resolveBadgeAssetSrc(current.badge?.icon_url)}
            alt={title}
            className="w-full h-full object-contain"
          />
        </div>

        <div className="space-y-2">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-white border border-[#EFECE6] text-[11px] font-bold text-[#1B2B48]">
            <Award className="w-3.5 h-3.5 text-[#F5B817]" />
            {tier}
          </div>
          <h2 id="badge-unlock-title" className="text-2xl font-bold text-[#1B2B48] font-serif">
            {title}
          </h2>
          <p className="text-sm text-[#4B5563] leading-relaxed">{description}</p>
        </div>

        <div className="flex flex-col sm:flex-row gap-3 pt-2">
          <button
            type="button"
            onClick={() => void handleViewBadge()}
            className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-2xl bg-[#F5B817] hover:bg-[#e5aa10] text-[#1B2B48] font-bold text-sm shadow-sm transition-colors"
          >
            View Badge
            <ArrowRight className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => void markReadAndAdvance()}
            className="flex-1 px-5 py-3 rounded-2xl bg-white border border-[#EFECE6] hover:bg-stone-50 text-[#1B2B48] font-semibold text-sm transition-colors"
          >
            {queue.length > 1 ? "Next Badge" : "Awesome!"}
          </button>
        </div>
      </div>
    </div>
  );
}
