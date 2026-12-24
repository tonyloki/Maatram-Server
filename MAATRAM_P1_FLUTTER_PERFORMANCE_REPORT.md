# MAATRAM — P1.6 FLUTTER PERFORMANCE REPORT

**Branch:** `fix/priority-0-correctness-repair`

## 1. Networking Optimization (`mobile/lib/core/network/api_client.dart`)

- **Before**: `ApiClient.get()` executed a new Dio HTTP request on every call, allowing concurrent providers or widgets (e.g., `/volunteers/me`, `/notifications/unread-count`, `/gamification/achievements/me`) to trigger duplicate simultaneous network requests.
- **After**: Added `_inFlightGets` deduplication keyed by normalized `path + sorted queryParameters` (when `options == null`), sharing a single in-flight `Future<Response<T>>` and cleaning up in `finally`.
- **Preserved Guarantees**: Bounded exponential-backoff retries (`maxRetries = 2` on timeouts/503/504), `AuthInterceptor` single-flight token refresh, and explicit error propagation (`ApiException` — never converting network errors to empty success states).

## 2. State Management & UI Rendering (`mobile/lib/features/home/state/home_controller.dart`)

- `HomeController` uses independent `AsyncValue` fields per section (`profile`, `gamification`, `events`) and concurrent fetches in `loadAll()`, avoiding full-screen blocking on single-section errors.
- Verified with `flutter analyze --no-pub` on modified Dart files.
