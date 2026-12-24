"use client";

import React from "react";
import Image from "next/image";
import Link from "next/link";
import { format } from "date-fns";
import {
  Flame,
  ArrowRight,
  Calendar,
  MapPin,
  Video,
  AlertCircle,
  RefreshCw,
  CalendarSearch,
} from "lucide-react";
import { EventItem } from "@/types";

interface RecommendedEventsSectionProps {
  events: EventItem[];
  isLoading: boolean;
  error?: string | null;
  onRetry?: () => void;
}

export function RecommendedEventsSection({
  events,
  isLoading,
  error,
  onRetry,
}: RecommendedEventsSectionProps) {
  const displayCards = (events || []).slice(0, 2).map((ev) => {
    const startDate = ev.start_time ? new Date(ev.start_time) : null;
    const dateStr = startDate ? format(startDate, "d MMM yyyy") : "Upcoming";
    const isOnline = ev.mode === "ONLINE";
    const isSchool = ev.category.toLowerCase().includes("school");
    const imageSrc = isSchool
      ? "/assets/maatram/photography/school-visit.jpg"
      : "/assets/maatram/photography/mock-interview.jpg";

    return {
      id: ev.id,
      title: ev.title,
      category: ev.category,
      mode: ev.mode,
      date: dateStr,
      location: ev.location || (isOnline ? "Virtual Meet" : "Field Location"),
      description:
        ev.description ||
        "Engage with motivated scholars and make an enduring impact through Maatram volunteering.",
      imageSrc,
      modePill: isOnline
        ? { label: "Online", bg: "bg-[#EDE9FE] text-[#6D28D9] border-[#DDD6FE]" }
        : { label: "Onsite", bg: "bg-[#DCFCE7] text-[#166534] border-[#BBF7D0]" },
      categoryPill: isSchool
        ? { label: ev.category, bg: "bg-[#FEF3C7] text-[#92400E] border-[#FDE68A]" }
        : { label: ev.category, bg: "bg-[#E0F2FE] text-[#0369A1] border-[#BAE6FD]" },
    };
  });

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-[#1F2421]">
          <Flame className="w-5 h-5 text-[#D97706] fill-[#F5B817]" />
          <h3 className="text-base sm:text-lg font-extrabold tracking-tight">
            Recently Viewed / Recommended Opportunities
          </h3>
        </div>
        <Link
          href="/volunteer/events"
          className="text-xs font-bold text-[#B45309] hover:text-[#946C00] hover:underline flex items-center gap-1 transition-colors"
        >
          <span>View All Events</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </div>

      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-6">
          {[0, 1].map((idx) => (
            <div
              key={idx}
              className="bg-white rounded-2xl border border-[#EFECE6] overflow-hidden animate-pulse"
            >
              <div className="h-40 w-full bg-stone-200/70" />
              <div className="p-5 space-y-3">
                <div className="h-4 w-3/4 bg-stone-200 rounded" />
                <div className="h-3 w-full bg-stone-100 rounded" />
                <div className="h-3 w-2/3 bg-stone-100 rounded" />
              </div>
            </div>
          ))}
        </div>
      ) : error ? (
        <div className="bg-white rounded-2xl border border-red-200 p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-500 shrink-0 mt-0.5" />
            <div>
              <p className="text-sm font-bold text-[#1F2421]">
                Unable to load recommended opportunities
              </p>
              <p className="text-xs text-[#6B7280] mt-0.5">{error}</p>
            </div>
          </div>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#F5B817] hover:bg-[#e5aa10] text-[#1B2B48] text-xs font-bold transition-colors shrink-0"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Retry</span>
            </button>
          )}
        </div>
      ) : displayCards.length === 0 ? (
        <div className="bg-white rounded-2xl border border-[#EFECE6] p-8 text-center space-y-3">
          <div className="w-11 h-11 rounded-full bg-[#FAF8F5] border border-[#EFECE6] flex items-center justify-center mx-auto text-[#D97706]">
            <CalendarSearch className="w-5 h-5" />
          </div>
          <div className="space-y-1">
            <h4 className="text-sm font-bold text-[#1F2421]">
              No upcoming opportunities available
            </h4>
            <p className="text-xs text-[#6B7280] max-w-md mx-auto">
              There are no live published volunteering events for the selected year right now.
            </p>
          </div>
          <Link
            href="/volunteer/events"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#FAF8F5] border border-[#EFECE6] hover:border-[#F5B817] text-xs font-bold text-[#1B2B48] transition-colors"
          >
            <span>Browse All Events</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-6">
          {displayCards.map((card) => (
            <div
              key={card.id}
              className="bg-white rounded-2xl border border-[#EFECE6] shadow-xs hover:border-[#F5B817]/60 hover:shadow-md transition-all overflow-hidden flex flex-col justify-between group"
            >
              {/* Top Thumbnail Image */}
              <div className="relative h-40 w-full overflow-hidden bg-gray-100">
                <Image
                  src={card.imageSrc}
                  alt={card.title}
                  fill
                  sizes="(max-width: 640px) 100vw, 50vw"
                  className="object-cover object-center group-hover:scale-105 transition-transform duration-300"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-black/40 via-transparent to-transparent pointer-events-none" />

                {/* Mode & Category Tags on Image */}
                <div className="absolute top-3 left-3 flex flex-wrap items-center gap-2">
                  <span
                    className={`text-[11px] font-extrabold px-2.5 py-0.5 rounded-full border shadow-2xs ${card.modePill.bg}`}
                  >
                    {card.modePill.label}
                  </span>
                  <span
                    className={`text-[11px] font-extrabold px-2.5 py-0.5 rounded-full border shadow-2xs ${card.categoryPill.bg}`}
                  >
                    {card.categoryPill.label}
                  </span>
                </div>

                {/* Date Badge */}
                <div className="absolute bottom-3 left-3 bg-white/95 backdrop-blur-xs px-2.5 py-1 rounded-lg text-[11px] font-extrabold text-[#1F2421] shadow-2xs flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-[#F5B817]" />
                  <span>{card.date}</span>
                </div>
              </div>

              {/* Card Content */}
              <div className="p-5 flex-1 flex flex-col justify-between space-y-3">
                <div className="space-y-1.5">
                  <h4 className="text-sm sm:text-base font-extrabold text-[#1F2421] group-hover:text-[#946C00] transition-colors line-clamp-1">
                    {card.title}
                  </h4>
                  <p className="text-xs text-[#6B7280] line-clamp-2 leading-relaxed">
                    {card.description}
                  </p>
                </div>

                {/* Bottom Location & Action */}
                <div className="pt-2 border-t border-[#EFECE6]/80 flex items-center justify-between text-xs">
                  <span className="text-[#6B7280] flex items-center gap-1 font-medium truncate max-w-[160px]">
                    {card.mode === "ONLINE" ? (
                      <Video className="w-3.5 h-3.5 text-blue-500 shrink-0" />
                    ) : (
                      <MapPin className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                    )}
                    <span className="truncate">{card.location}</span>
                  </span>

                  <Link
                    href={`/volunteer/events/${card.id}`}
                    className="font-extrabold text-[#B45309] group-hover:text-[#D97706] hover:underline flex items-center gap-1 shrink-0"
                  >
                    <span>View Event</span>
                    <ArrowRight className="w-3 h-3" />
                  </Link>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

