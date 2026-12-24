# MAATRAM — P2 IMPLEMENTATION ROADMAP

**Prerequisite:** Priority 0 & Priority 1 closed. All items below preserve existing API contracts, badge rules, and uncommitted work.

---

## 1. Prioritized Implementation Plan

| Phase | Priority | Item | Exact Screens / Files Affected | Dependencies | Acceptance Criteria | Testing Requirements |
|---|---|---|---|---|---|---|
| **P2.1** | **P0** | **Build Admin Reports & Async Excel Export UI** | `web/src/app/admin/reports/page.tsx`, `web/src/components/navigation/admin-sidebar.tsx` | Existing `/api/v1/reports/*` and `/reports/exports/*` endpoints (from P0.1/P0.2.1) | 1. Sidebar includes `Reports & Exports` link.<br>2. Admins can view all 6 reports with year/date filters.<br>3. Admins can trigger async `.xlsx` export, poll `PENDING -> PROCESSING -> COMPLETED/FAILED`, retry failed exports, and download `.xlsx` via authenticated endpoint. | TypeScript `tsc --noEmit`, browser E2E screenshot verification of export trigger + download. |
| **P2.2** | **P1** | **Flutter Leaderboard Year Filter & Pagination** | `mobile/lib/features/leaderboard/data/leaderboard_repository.dart`, `mobile/lib/features/leaderboard/state/leaderboard_controller.dart`, `mobile/lib/features/leaderboard/presentation/leaderboard_screen.dart` | `yearFilterProvider` | 1. Leaderboard watches `yearFilterProvider` and passes `cycle_year`.<br>2. Supports `loadMore()` pagination beyond 50 rows.<br>3. Preserves anonymity consent masking. | `flutter analyze`, Flutter widget/controller unit test for `cycle_year` & `loadMore()`. |
| **P2.3** | **P1** | **Admin Outbox / Notification Monitoring & Settings Clarity** | `web/src/app/admin/settings/page.tsx`, optional `/admin/operations` or `/admin/notifications` | Existing backend outbox/audit endpoints | 1. Clearly label read-only governance directives vs live operational health.<br>2. Surface failed/dead-letter communication jobs or export status if an admin endpoint is wired. | `tsc --noEmit` + RBAC check (`ADMIN` / `SUPER_ADMIN` only). |
| **P2.4** | **P2** | **Design Token & Contrast Alignment** | `web/src/app/globals.css`, `web/src/app/admin/layout.tsx`, `web/src/components/navigation/admin-shell.tsx` | None | 1. Replace `#FAF8F3` with `#FAF8F5`.<br>2. Align Navy (`#1B2B48`) headings and warm secondary text tokens with WCAG AA contrast. | Visual diff + `tsc --noEmit`. |
| **P2.5** | **P2/P3** | **Flutter & Web Polish** | `mobile/lib/features/more/presentation/notifications_screen.dart`, `mobile/lib/features/*/presentation/*_placeholder_screen.dart`, `mobile/lib/core/animations/`, `web/src/app/volunteer/profile/page.tsx` | None | 1. Add notification pagination.<br>2. Respect `MediaQuery.disableAnimations`.<br>3. Remove unused placeholder screens after verifying router references. | `flutter analyze`, `flutter test`, `tsc --noEmit`. |

---

## 2. Recommended Execution Order

1. **P2.1** (unblocks the only P0 missing Admin Web workflow: Reports & Exports).
2. **P2.2** (closes cross-platform parity on Flutter Leaderboard).
3. **P2.4** (low-risk design token alignment across Web & Admin).
4. **P2.3 & P2.5** (Admin operational polish, Flutter notifications pagination, reduced-motion, and cleanup).
