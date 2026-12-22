import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../auth/auth_controller.dart';
import '../network/api_client.dart';

/// Per-user global calendar-year filter persisted on the backend (/users/me/year-filter).
class YearFilterNotifier extends StateNotifier<int> {
  final ApiClient _apiClient;

  YearFilterNotifier({
    required ApiClient apiClient,
    int? initialYear,
  })  : _apiClient = apiClient,
        super(initialYear ?? DateTime.now().year);

  void syncFromServer(int? serverYear) {
    final target = (serverYear != null && serverYear >= 2020)
        ? serverYear
        : DateTime.now().year;
    if (state != target) {
      state = target;
    }
  }

  Future<void> setYear(int year) async {
    state = year;
    try {
      await _apiClient.patch('/users/me/year-filter', data: {'cycle_year': year});
    } catch (_) {
      // Keep local selection even if offline
    }
  }
}

final yearFilterProvider =
    StateNotifierProvider<YearFilterNotifier, int>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  // Reset when authenticated user changes so two users never share a year selection
  ref.watch(authControllerProvider.select((s) => s.session?.userId));
  return YearFilterNotifier(apiClient: apiClient);
});
