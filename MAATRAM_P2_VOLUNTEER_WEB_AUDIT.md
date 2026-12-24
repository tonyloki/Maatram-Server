# MAATRAM — P2.0 VOLUNTEER WEB AUDIT

**Application:** Next.js Volunteer Web (`web/src/app/`)
**Inspection Method:** Static source inspection (no live browser run in this read-only audit).

---

## 1. Route & Screen Inventory

- **Public / Auth**: `/`, `/about`, `/impact`, `/login`, `/register`, `/register/confirmation`, `/verify-email`, `/forgot-password`, `/reset-password`, `/onboarding/pending`, `/onboarding/rejected`, `/onboarding/status`.
- **Authenticated Volunteer**:
  - `/volunteer/dashboard` (`web/src/app/volunteer/dashboard/page.tsx`)
  - `/volunteer/events` (`web/src/app/volunteer/events/page.tsx`) & `/volunteer/events/[id]`
  - `/volunteer/activity` (`web/src/app/volunteer/activity/page.tsx`)
  - `/volunteer/leaderboard` (`web/src/app/volunteer/leaderboard/page.tsx`)
  - `/volunteer/notifications` (`web/src/app/volunteer/notifications/page.tsx`)
  - `/volunteer/profile` (`web/src/app/volunteer/profile/page.tsx`)
  - `/achievements/[id]` (`web/src/app/achievements/[id]/page.tsx`)

---

## 2. Screen-by-Screen Findings

| Screen | API Integration | Loading / Error / Empty States | Findings & Priority |
|---|---|---|---|
| **Login & Registration** | `POST /auth/login`, `/auth/register`, `/auth/verify-email` | Explicit error alerts | **PASS** — clean validation and CSRF/cookie handling. |
| **Volunteer Dashboard** | `/volunteers/me`, `/gamification/summary`, `/registrations/me`, `/events` | Independent `summaryLoading`, `regsLoading`, `eventsLoading` + `requestSeqRef` + `AbortController` | **P2**: `RecommendedEventsSection` uses real API data, but `events/page.tsx` maps categories to local static `/assets/maatram/photography/*.jpg` when `banner_url` is absent. |
| **Events Discovery & Details** | `/events`, `/events/{id}`, `/events/{id}/register` | Search, category filter, empty/error states | **P2**: Category filter options should stay 100% aligned with backend `chk_events_category` (`SCHOOL_VISIT`, `MOCK_INTERVIEW`, `BGV`, `ADMISSIONS`, `PANEL_INTERVIEW`, `CAREER_GUIDANCE`, `OTHER`). |
| **Activity & Points History** | `/registrations/me`, `/attendance/me`, `/gamification/ledger` | Skeleton loading, error retry, empty state (`L215-320`) | **PASS** — clear tab separation (`Upcoming`, `Ongoing`, `Past`). |
| **Leaderboard** | `/gamification/leaderboard`, `/volunteers/me` | Year-filtered, anonymity-respecting | **P2**: Ensure pagination controls are prominent when >20 volunteers exist. |
| **Notifications** | `/notifications/me`, `/notifications/{id}/read`, `/notifications/read-all` | Loading, error, empty states | **P3**: Add unread-only filter toggle persistence if helpful. |
| **Profile, Badges & Consent** | `/volunteers/me`, `/gamification/achievements/me`, `/consent/me` | Real 3D badge PNGs + progress bars | **P2**: High vertical density on `profile/page.tsx` (~800+ lines); consider splitting into subcomponents. |
