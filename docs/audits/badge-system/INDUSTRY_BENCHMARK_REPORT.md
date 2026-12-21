# Maatram Digital Badge System — Industry Benchmark Report

**Platforms Benchmarked**: LeetCode, GitHub Achievements, Stack Overflow Badges, Duolingo Achievements, and Open Badges 3.0 (1EdTech)

---

## 1. Capability Comparison Matrix

| Capability | LeetCode | GitHub | Stack Overflow | Duolingo | Open Badges 3.0 | Maatram |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Automatic awards** | Yes (submission/contest) | Yes (PR/star/sponsor) | Yes (scheduled + event) | Yes (lesson/XP/streak) | Issuer-driven | **Yes** (event/approval/period) |
| **Objective criteria** | Yes (ACs, days, rating) | Yes (merged PRs, stars) | Yes (score, views, tags) | Yes (XP, streak days) | Yes (`achievement.criteria`) | **Yes** (19 SQL/strategy rules) |
| **Progress tracking** | Partial (monthly calendar) | Yes (tier counts) | Partial (badge tracker) | Yes (progress bars/levels) | N/A (credential spec) | **Yes** (`current_value` & `%`) |
| **Streaks** | Yes (daily + coin patch) | No | Yes (Fanatic 100d) | Yes (daily + freezes) | No | **Yes** (3/6/12 consecutive months) |
| **Tiered achievements** | Yes (Knight/Guardian) | Yes (Default/Bronze/Silver/Gold) | Yes (Bronze/Silver/Gold) | Yes (1–10 levels) | Optional | **Yes** (Starter..Platinum) |
| **Historical awards** | Yes (annual/monthly) | Yes (earned date) | Yes (earned timestamp) | Yes (level history) | Yes (`validFrom`/`issuanceDate`) | **Yes** (`awarded_at` + `evaluation_period`) |
| **Evidence** | Yes (submission/contest) | Yes (linked PRs/repos) | Yes (linked post/tag) | No | Yes (signed `evidence` array) | **Yes** (`evidence_metadata` JSONB) |
| **Public profiles** | Yes | Yes (sidebar + privacy toggle) | Yes | Yes | Holder wallet / VP | **Partial** (private own-profile; no public share URL) |
| **Notifications** | Yes | No (silent unlock) | Yes (inbox banner) | Yes (push + celebration) | Optional | **Yes** (in-app + FCM push) |
| **Verification** | Platform-hosted | Platform-hosted | Platform-hosted | Platform-hosted | **W3C VC / DID / Bitstring** | Internal DB only (not W3C VC yet) |
| **Sharing** | Social card | Profile link | Profile link | Social card | Portable VC-JWT / baked PNG | **Partial** (in-app snackbar; no public link/VC) |
| **Admin controls** | Internal | Internal | Moderator/staff tools | Internal | Revocation status list | **Yes** (toggle, inspect, audited revoke) |

---

## 2. Platform-by-Platform Takeaways for Maatram

- **LeetCode**: Monthly calendar check-ins and period-finalized contest tiers map directly to Maatram's `Steady Stepper` / `Unstoppable` / `Evergreen Volunteer` monthly streaks and `Top 10 Trailblazer` / `Impact Champion` finalized period evaluations.
- **GitHub Achievements**: Cleanly separates private vs public visibility and explains exact qualifying activity on click. Maatram's `AchievementDetailsModal` follows this pattern, though public volunteer profile sharing is not yet implemented.
- **Stack Overflow**: Distinguishes one-time onboarding/milestone badges from repeatable/period badges (`evaluation_period` in Maatram's `volunteer_achievements`). Maatram's 5-tier ladder (`Starter -> Bronze -> Silver -> Gold -> Platinum`) is consistently enforced via `chk_achievements_tier`.
- **Duolingo**: Communicates incremental progress clearly (`current / target` + progress bar). Maatram now exposes `current_value`, `progress_percent`, and a `CircularProgressIndicator` / `LinearProgressIndicator` on every locked badge.
- **Open Badges 3.0 (1EdTech)**: Maatram's `achievement_definitions` + `volunteer_achievements` (`awarded_at`, `evidence_metadata`, `status='EARNED'|'REVOKED'`, `revocation_reason`) already captures the core data model needed for W3C Verifiable Credentials (`AchievementCredential`), **but is currently an internal achievement award, not a cryptographically signed portable credential** (lacks issuer DID/signing keys, `VC-JWT` / Data Integrity Proof, and `BitstringStatusListEntry` endpoint).

---

## 3. Maatram Internal Assessment Scorecard (0–5 Scale)
> *Note: The scores below represent an **internal engineering assessment** based on code inspection and test execution, not an external industry certification.*

| Dimension | Score | Status | Evidence & Rationale |
| :--- | :---: | :--- | :--- |
| 1. Achievement design | 5 | Implemented & Verified | Original 3D PNG artwork preserved in `mobile/assets/badges/` with Earned/In-Progress/Locked states. |
| 2. Criteria clarity | 4 | Implemented & Verified | All 19 badges have explicit criteria, target, unit, and scope; mentor conflicts resolved via approval. |
| 3. Automatic evaluation | 5 | Implemented & Verified | 10 strategy evaluators in `achievement_engine.py` hooked into approval, registration, and event completion. |
| 4. Award reliability | 5 | Implemented & Verified | Savepoint + `uq_volunteer_achievement_period` prevents duplicates even under concurrency. |
| 5. Progress tracking | 4 | Implemented & Verified | Real-time `current_value` & `progress_percent` computed from PostgreSQL ledger/attendance. |
| 6. Streak handling | 4 | Implemented & Verified | Timezone-aware (`Asia/Kolkata`) consecutive-month calculation; non-consecutive gaps do not unlock. |
| 7. Ranking | 4 | Implemented & Verified | Deterministic tie-breaking (`total_points DESC, first_awarded_at ASC`) with period finalization. |
| 8. Evidence | 4 | Implemented & Verified | `evidence_metadata` JSONB stored per award; role-specific mentoring evidence is event-category-based. |
| 9. Historical records | 5 | Implemented & Verified | Lifetime awards preserved across `cycle_year` filters; soft revocation preserves audit trail. |
| 10. Profile presentation | 4 | Implemented & Verified | Dedicated **Achievements** tab on `ProfileScreen` grouped by 5 categories. |
| 11. Notifications | 4 | Implemented & Verified | In-app `Notification(type='ACHIEVEMENT_UNLOCKED')` + FCM push created once per award. |
| 12. Sharing | 2 | Partially Implemented | Share button shows snackbar; lacks public verification URL or Open Badges export. |
| 13. Privacy | 5 | Implemented & Verified | Volunteer APIs strictly scope to `current_user`; no cross-volunteer leakage. |
| 14. Admin management | 4 | Implemented & Verified | Backend APIs complete (catalogue, toggle, awards, revoke, evaluate-period); web UI repo empty. |
| 15. Verification | 2 | Internal Only | Database-verified; not yet W3C Open Badges 3.0 cryptographically signed. |
| 16. Scalability | 4 | Implemented & Verified | Aggregate SQL queries + composite indexes; period leaderboard runs on-demand/scheduled. |
| 17. User motivation | 4 | Implemented & Verified | Clear category progression from `Starter` onboarding to `Platinum` 100h / #1 rank. |
| 18. Mobile experience | 5 | Implemented & Verified | Zero-overflow Flutter UI verified across 320dp–768dp viewports. |

**Overall Average**: **4.1 / 5.0** — Production-grade internal achievement platform; future roadmap items are public shareable credential URLs and Open Badges 3.0 VC signing.
