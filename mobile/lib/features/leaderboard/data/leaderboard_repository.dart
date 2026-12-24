import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../core/models/leaderboard_model.dart';
import '../../../core/network/api_client.dart';
import '../../../core/auth/auth_controller.dart';

final leaderboardRepositoryProvider = Provider<LeaderboardRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return LeaderboardRepository(apiClient: apiClient);
});

class LeaderboardRepository {
  final ApiClient _apiClient;

  LeaderboardRepository({required ApiClient apiClient})
      : _apiClient = apiClient;

  /// Fetch paginated leaderboard rankings for the given category and cycle year.
  Future<LeaderboardPageModel> getLeaderboard({
    String category = 'overall',
    int? cycleYear,
    int page = 1,
    int pageSize = 20,
  }) async {
    final cat = category.toLowerCase();
    String endpoint;
    if (cat == 'students' || cat == 'student') {
      endpoint = '/gamification/leaderboard/student';
    } else if (cat == 'alumni') {
      endpoint = '/gamification/leaderboard/alumni';
    } else if (cat == 'corporate') {
      endpoint = '/gamification/leaderboard/corporate';
    } else {
      endpoint = '/gamification/leaderboard/overall';
    }

    final response = await _apiClient.get<Map<String, dynamic>>(
      endpoint,
      queryParameters: {
        'page': page,
        'page_size': pageSize,
        if (cycleYear != null) 'cycle_year': cycleYear,
      },
    );

    if (response.data != null) {
      return LeaderboardPageModel.fromJson(response.data!);
    }

    return LeaderboardPageModel(
      cycleYear: cycleYear ?? DateTime.now().year,
      category: category.toUpperCase(),
      items: const [],
      total: 0,
      page: page,
      pageSize: pageSize,
      totalPages: 1,
    );
  }
}
