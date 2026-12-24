# MAATRAM — P2.0 ADMIN WEB AUDIT

**Application:** Next.js Admin Workspace (`web/src/app/admin/`)
**Navigation:** `AdminShell` (`web/src/components/navigation/admin-shell.tsx`) + `AdminSidebar` (`web/src/components/navigation/admin-sidebar.tsx`)
**Inspection Method:** Static source inspection.

---

## 1. Navigation vs Route Inventory

`ADMIN_NAV_ITEMS` (`admin-sidebar.tsx:20-56`) exposes **7** links:
1. `/admin/dashboard`
2. `/admin/volunteers`
3. `/admin/events`
4. `/admin/leaderboard`
5. `/admin/achievements`
6. `/admin/audit-logs`
7. `/admin/settings`

**Routes existing in `web/src/app/admin/` that are NOT in `AdminSidebar`:**
- `/admin/reports` (`web/src/app/admin/reports/page.tsx`) — **redirects to `/admin/dashboard`!**
- `/admin/operations` (`web/src/app/admin/operations/page.tsx`) — redirects to `/admin/dashboard`.
- `/admin/attendance` (standalone attendance route).
- `/admin/applications` & `/admin/applications/[id]` (handled via `/admin/volunteers` tabs, direct route unlinked).

---

## 2. Prioritized Admin Web Findings

| Priority | Area | Finding | Impact |
|---|---|---|---|
| **P0** | **Reports & Exports (`/admin/reports`)** | `web/src/app/admin/reports/page.tsx` is a 5-line `redirect("/admin/dashboard")`, and `AdminSidebar` has no Reports link. | Administrators have **no UI** for the 6 backend reports (`/reports/student-contributions`, `/alumni-contributions`, `/alumni-consistency`, `/inactive-volunteers`, `/interview-availability`, `/organisation-contributions`) or async `.xlsx` export trigger/status/download/retry (`/reports/export`, `/reports/exports/{id}`). |
| **P1** | **Notifications & Outbox Monitoring** | No `/admin/notifications` or outbox/dead-letter inspection UI exists in `web/src/app/admin/`. | Admins cannot inspect failed `CommunicationJob` / `DEAD_LETTER` push/email items from the web UI. |
| **P1** | **Settings (`/admin/settings`)** | `web/src/app/admin/settings/page.tsx` renders static informational cards ("Locked architectural parameters") with zero API calls. | Useful as a policy reference, but lacks live operational status (e.g. export limits, scheduler status) or clear "Read-only System Directives" labeling. |
| **P2** | **Theme & Surface Consistency** | `AdminShell` uses `bg-[#FAF8F3]` instead of `#FAF8F5`; `AdminSidebar` uses `#16171A` charcoal instead of `#1B2B48` navy. | Visual drift between Volunteer Web, Admin Web, and Mobile. |
| **P2** | **Attendance & Event Sub-routes** | `/admin/events/[id]/attendance`, `/complete`, `/participants` work via event detail, while top-level `/admin/attendance` is unlinked from sidebar. | Clarify IA: either link `/admin/attendance` in sidebar or consolidate clearly under Manage Events. |
