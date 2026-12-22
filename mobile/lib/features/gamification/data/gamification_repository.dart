import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../core/auth/auth_controller.dart';
import '../../../core/models/achievement_model.dart';
import '../../../core/models/gamification_summary_model.dart';
import '../../../core/models/point_ledger_model.dart';
import '../../../core/network/api_client.dart';

final gamificationRepositoryProvider = Provider<GamificationRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return GamificationRepository(apiClient: apiClient);
});

class GamificationRepository {
  final ApiClient _apiClient;

  GamificationRepository({required ApiClient apiClient})
      : _apiClient = apiClient;

  /// Retrieve personal gamification summary
  Future<GamificationSummaryModel?> getSummary() async {
    try {
      final response = await _apiClient.get<Map<String, dynamic>>(
        '/gamification/summary',
      );
      if (response.data != null) {
        return GamificationSummaryModel.fromJson(response.data!);
      }
    } catch (_) {
      return null;
    }
    return null;
  }

  /// Retrieve paginated point ledger transactions
  Future<PointLedgerModel?> getLedger({int page = 1, int pageSize = 50}) async {
    try {
      final response = await _apiClient.get<Map<String, dynamic>>(
        '/gamification/ledger',
        queryParameters: {'page': page, 'page_size': pageSize},
      );
      if (response.data != null) {
        return PointLedgerModel.fromJson(response.data!);
      }
    } catch (_) {
      return null;
    }
    return null;
  }

  /// Retrieve available and earned achievements/badges with optional year filter
  Future<VolunteerAchievementsModel?> getAchievements({
    int? cycleYear,
    String? category,
  }) async {
    final params = <String, dynamic>{};
    if (cycleYear != null) params['cycle_year'] = cycleYear;
    if (category != null && category.isNotEmpty) params['category'] = category;

    final response = await _apiClient.get<Map<String, dynamic>>(
      '/gamification/achievements/me',
      queryParameters: params.isEmpty ? null : params,
    );
    if (response.data != null) {
      return VolunteerAchievementsModel.fromJson(response.data!);
    }
    return null;
  }

  /// Retrieve individual badge detail and qualifying evidence
  Future<AchievementModel?> getAchievementDetail(
    String badgeId, {
    int? cycleYear,
  }) async {
    final params = <String, dynamic>{};
    if (cycleYear != null) params['cycle_year'] = cycleYear;

    final response = await _apiClient.get<Map<String, dynamic>>(
      '/gamification/achievements/$badgeId',
      queryParameters: params.isEmpty ? null : params,
    );
    if (response.data != null) {
      return AchievementModel.fromJson(response.data!);
    }
    return null;
  }
}

/// Incrementing this provider triggers automatic achievement refetch across mounted Profile/Me views.
final achievementsRefreshProvider = StateProvider<int>((ref) => 0);
