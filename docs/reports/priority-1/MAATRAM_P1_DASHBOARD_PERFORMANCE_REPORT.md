# MAATRAM — P1.4 DASHBOARD PERFORMANCE REPORT

**Branch:** `fix/priority-0-correctness-repair`

## 1. Volunteer Website Dashboard (`web/src/app/volunteer/dashboard/page.tsx`)

- **Before**: Dispatched 4 parallel requests via `Promise.allSettled` (`/volunteers/me`, `/gamification/summary`, `/registrations/me`, `/events`), but gated the entire dashboard behind a single shared `isLoading` boolean and silently ignored rejected `profile`, `summary`, and `registrations` requests.
- **After**: Replaced the single `isLoading` gate with independent section loading states (`summaryLoading`, `regsLoading`, `eventsLoading`) and surfaced failures in `profile`, `summary`, and `registrations` via the non-blocking retry banner while keeping `eventsError` isolated to `RecommendedEventsSection`.
- **Caching**: `web/src/lib/api-client.ts` provides in-flight GET deduplication (`inFlightGetRequests`), short-lived response caching (`responseMemoryCache`) with mutation-triggered prefix invalidation (`invalidateCacheForMutation`), and automatic cache clearing on token changes (`setAccessToken`).

## 2. Admin Dashboard (`web/src/app/admin/dashboard/page.tsx`)

- Single `/admin/dashboard?cycle_year=...` endpoint with year-filter scoping and `responseMemoryCache` invalidation on `/applications`, `/events`, `/registrations`, `/attendance`, `/gamification`, and `/admin/achievements` mutations.

## 3. Flutter Home Dashboard (`mobile/lib/features/home/state/home_controller.dart`)

- Already uses independent `AsyncValue` states per section (`profile`, `gamification`, `events`) with concurrent fetches in `loadAll()`, preventing one slow/failed section from blocking others.
