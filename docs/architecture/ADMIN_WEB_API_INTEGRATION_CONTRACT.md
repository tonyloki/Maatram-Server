# Admin Web & FastAPI Integration Contract — Digital Badges & Outbox

## 1. Authentication & Security Requirements
- **Auth**: `HttpOnly` cookie + in-memory Bearer access token (`web/src/lib/api-client.ts`).
- **RBAC**: Every endpoint enforces `require_role("ADMIN", "SUPER_ADMIN")` on the backend.
- **CSRF**: Mutating endpoints (`PATCH`, `POST`) enforce `Depends(verify_csrf)` requiring `X-CSRF-Token` matching the `csrf_token` cookie.

## 2. Admin Achievement Endpoints
| Method & Path | Purpose | Request / Query | Response Schema |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/admin/achievements/overview` | Aggregate dashboard metrics | — | `AdminAchievementOverviewResponse` |
| `GET /api/v1/admin/achievements` | List all 19 badge definitions + counts | — | `AdminAchievementCatalogueResponse` |
| `PATCH /api/v1/admin/achievements/{badge_id}` | Activate / deactivate badge | `{"is_active": bool}` | `AdminAchievementCatalogueItem` |
| `GET /api/v1/admin/achievements/awards` | Search/filter all awards | `badge_id`, `status`, `search`, `page`, `page_size` | `AdminBadgeAwardsListResponse` |
| `GET /api/v1/admin/achievements/{badge_id}/awards` | Paginated awards for one badge | `page`, `page_size` | `AdminBadgeAwardsListResponse` |
| `POST /api/v1/admin/achievements/awards/{award_id}/revoke` | Revoke award with audit log | `{"reason": str (5..500)}` | `AdminBadgeAwardItem` |
| `POST /api/v1/admin/achievements/evaluate-period` | Evaluate finalized month/quarter | `{"period_type": "MONTH"\|"QUARTER", "period_key": str}` | `PeriodEvaluationResponse` |

## 3. Admin Outbox Endpoints
| Method & Path | Purpose | Notes |
| :--- | :--- | :--- |
| `GET /api/v1/admin/outbox/jobs` | List outbox jobs (`status`, `channel`, pagination) | Distinguishes `PENDING`, `PROCESSING`, `SENT`, `FAILED`, `DEAD_LETTER`. |
| `GET /api/v1/admin/outbox/dead-letter` | List `DEAD_LETTER` jobs | — |
| `POST /api/v1/admin/outbox/jobs/{job_id}/retry` | Requeue transient failed/DLQ job | Rejects permanent FCM token errors (`400 PERMANENT_FAILURE_NOT_RETRYABLE`). |

## 4. UI Implementation (`web/src/app/admin/achievements/page.tsx`)
- Uses Maatram design tokens (`#FAF8F5`, `#F5B817`, `#1B2B48`, `#FFFFFF`, `#EFECE6`, `#827D73`).
- Renders the 19 original 3D badge PNGs from `web/public/assets/badges/*.png`.
- Blocks submission of unfinished `Asia/Kolkata` periods on the client and enforces `PERIOD_NOT_FINALIZED` (`400`) on the backend.
