# MAATRAM — P2.0 FLUTTER MOBILE AUDIT

**Application:** Flutter Mobile (`mobile/lib/`)
**Inspection Method:** Static source inspection + `flutter analyze` (no live emulator/device screenshots executed in this read-only audit).

---

## 1. Navigation & Screen Architecture

- **Bottom Navigation** (`mobile/lib/core/widgets/navigation/bottom_nav_bar.dart`): 4 tabs (`Home` `/home`, `Events` `/events`, `Leaderboard` `/leaderboard`, `More` `/more`) with gold active capsule (`#F5B817`), `#FFFFFF` bar, `#EFECE6` top border, and `SafeArea(top: false)`.
- **Core Flows**: Auth (`login`, `forgot_password`, `reset_password`, `verify_email`), 6-step Registration + Onboarding status screens, Home Dashboard (`home_screen.dart`), Events (`events_screen.dart`, `event_details_screen.dart`, `my_activity_screen.dart`, `activity_details_screen.dart`), Gamification (`achievements_screen.dart`, `achievement_detail_screen.dart`, `points_overview_screen.dart`, `points_history_screen.dart`), Leaderboard (`leaderboard_screen.dart`), More (`more_screen.dart`, `profile_screen.dart`, `edit_profile_screen.dart`, `notifications_screen.dart`, `notification_details_screen.dart`, `privacy_screen.dart`, `app_settings_screen.dart`).
- **Legacy Files Present**: `home_placeholder_screen.dart`, `events_placeholder_screen.dart`, `more_placeholder_screen.dart`.

---

## 2. Prioritized Flutter Findings

| Priority | Area | Finding | File Reference |
|---|---|---|---|
| **P1** | **Leaderboard Year Filter & Pagination** | `LeaderboardRepository` hardcodes `{'page': 1, 'page_size': 50}` without `cycle_year` or `loadMore()` pagination. | `mobile/lib/features/leaderboard/data/leaderboard_repository.dart:36` |
| **P2** | **Notifications Pagination** | `notifications_screen.dart` loads notifications without infinite-scroll `loadMore()` pagination controls when >20 items exist. | `mobile/lib/features/more/presentation/notifications_screen.dart` |
| **P2** | **Home & Events Error Parity** | Recently fixed in P1 Gap: `EventsRepository.getEvents()` now rethrows errors, `EventsController` watches `yearFilterProvider` and supports `loadMore()`, and `ApiClient` deduplicates concurrent GETs. However, `HomeRepository.getRegistrations()` still catches `(_)` and returns `{}` silently. | `mobile/lib/features/home/data/home_repository.dart:80` |
| **P3** | **Placeholder Cleanup** | Unused `*_placeholder_screen.dart` files remain in `home/`, `events/`, and `more/`. | `mobile/lib/features/*/presentation/*_placeholder_screen.dart` |
| **P3** | **Accessibility & Reduced Motion** | Verify `MediaQuery.disableAnimations` across `core/animations/` (`AnimatedCounter`, `AnimatedProgress`, `FadeSlideIn`) and add explicit `Semantics` labels on icon-only buttons. | `mobile/lib/core/animations/` |
