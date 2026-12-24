# MAATRAM — P2.0 COMPLETE UI/UX & PRODUCT EXPERIENCE AUDIT

**Branch:** `fix/priority-0-correctness-repair` (read-only inspection; no code or database changes)
**Scope:** Volunteer Web (Next.js), Admin Web (`web/src/app/admin/`), and Volunteer Mobile (Flutter).
**Evidence Basis:** Code inspection of routes, layouts, repositories, controllers, and design tokens across `web/src/` and `mobile/lib/`. Live browser/device screenshots were not executed in this read-only audit.

---

## 1. Application Architecture Overview

1. **Volunteer Web (`web/src/app/volunteer/` + public auth/landing pages)**: Next.js App Router + React + TypeScript, using `apiClient` (`web/src/lib/api-client.ts`) with in-memory JWT + HttpOnly refresh cookie + CSRF double-submit.
2. **Admin Web (`web/src/app/admin/`)**: Integrated inside the same Next.js project (`web/`), guarded by `AdminShell` (`web/src/components/navigation/admin-shell.tsx`, RBAC `ADMIN` / `SUPER_ADMIN`) and `AdminSidebar` (`web/src/components/navigation/admin-sidebar.tsx`). No separate standalone Admin Web repository exists locally.
3. **Volunteer Mobile (`mobile/lib/`)**: Flutter + Riverpod + GoRouter + Dio (`mobile/lib/core/network/api_client.dart`), sharing the same FastAPI backend (`/api/v1`).

---

## 2. Scorecard (Code-Inspection Assessment, 1–5 Scale)

| Dimension | Volunteer Web | Admin Web | Flutter Mobile | Key Reasoning |
|---|---:|---:|---:|---|
| **Visual Design** | 4.2 | 3.7 | 4.3 | Flutter (`#FAF8F5`, `#1B2B48`, `#F5B817`, Georgia/Roboto) closely matches the warm reference tokens; Volunteer Web uses `#1F2421` charcoal instead of `#1B2B48` navy; Admin Web mixes `#FAF8F3` and dark `#16171A` sidebar. |
| **UX** | 4.0 | 3.4 | 4.1 | Volunteer Web & Flutter have independent section loading and clear retry states; Admin Web redirects `/admin/reports` and `/admin/operations` to `/admin/dashboard`, leaving key workflows unreachable from UI. |
| **Functionality** | 4.3 | 3.2 | 4.0 | Volunteer Web covers full journey; Admin Web lacks Reports/Exports UI, Outbox/Notification monitoring UI, and interactive Settings; Flutter Leaderboard still lacks `cycle_year` and `loadMore()`. |
| **Accessibility** | 4.0 | 3.6 | 3.8 | Web has skip-to-content link and focus rings; Admin tables and custom icon buttons need consistent `aria-label`s; Flutter needs broader semantic labels/reduced-motion checks. |
| **Responsiveness** | 4.2 | 3.7 | 4.2 | Volunteer Web & Flutter handle mobile/desktop breakpoints well; Admin dense tables require horizontal scroll polish on tablet/mobile. |
| **Backend Integration** | 4.5 | 3.5 | 4.2 | Zero fabricated fallback events on Volunteer Dashboard; Flutter Events now propagates errors & `cycleYear`; Admin Reports UI is disconnected via redirect. |
| **Cross-Platform Consistency** | 4.1 | 3.5 | 4.0 | Year filter works across Volunteer Web and Flutter Home/Events, but Flutter Leaderboard (`page_size: 50`, no `cycle_year`) and Web/Flutter color tokens (`#1F2421` vs `#1B2B48`) diverge. |

---

## 3. Prioritized Findings Summary

- **P0 (Critical Usability / Missing Workflow)**:
  - `Admin Web`: `/admin/reports` (`web/src/app/admin/reports/page.tsx`) redirects to `/admin/dashboard`, and `AdminSidebar` has no Reports/Exports link — admins have **no UI** to view the 6 reports or trigger/download async `.xlsx` exports.
- **P1 (Major Functionality / Experience)**:
  - `Admin Web`: Missing Notification/Outbox dead-letter monitoring UI; `/admin/settings` is static read-only text; `/admin/attendance` and `/admin/applications` are unlinked in `AdminSidebar`.
  - `Flutter Mobile`: `LeaderboardRepository` (`mobile/lib/features/leaderboard/data/leaderboard_repository.dart:36`) hardcodes `page: 1, page_size: 50` without `cycle_year` or pagination.
- **P2 (Visual Consistency & Usability)**:
  - `Design System`: Web `globals.css` uses `#1F2421` / `#4B5563` instead of `#1B2B48` Navy / `#827D73` Secondary Text; `AdminShell` uses `#FAF8F3` instead of `#FAF8F5`.
  - `Volunteer Web`: `events/page.tsx` and `profile/page.tsx` still contain category-specific hardcoded stock image mappings.
- **P3 (Polish & Refinements)**:
  - Standardize `aria-label`s on icon-only buttons, unify empty/error card styling across Admin subpages, and remove legacy `*_placeholder_screen.dart` files in Flutter if unused.
