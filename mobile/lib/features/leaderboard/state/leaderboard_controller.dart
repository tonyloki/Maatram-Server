import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../core/auth/auth_controller.dart';
import '../../../core/models/leaderboard_model.dart';
import '../../../core/network/api_client.dart';
import '../../../core/state/year_filter_provider.dart';
import '../data/leaderboard_repository.dart';

class LeaderboardState {
  final bool isLoading;
  final bool isLoadingMore;
  final String? errorMessage;
  final String? loadMoreError;
  final String selectedCategory; // 'OVERALL', 'STUDENTS', 'ALUMNI'
  final int cycleYear;
  final List<LeaderboardItemModel> items;
  final int currentPage;
  final int totalPages;
  final int total;

  const LeaderboardState({
    this.isLoading = false,
    this.isLoadingMore = false,
    this.errorMessage,
    this.loadMoreError,
    this.selectedCategory = 'OVERALL',
    required this.cycleYear,
    this.items = const [],
    this.currentPage = 1,
    this.totalPages = 1,
    this.total = 0,
  });

  bool get hasMore => currentPage < totalPages;

  LeaderboardState copyWith({
    bool? isLoading,
    bool? isLoadingMore,
    String? errorMessage,
    String? loadMoreError,
    String? selectedCategory,
    int? cycleYear,
    List<LeaderboardItemModel>? items,
    int? currentPage,
    int? totalPages,
    int? total,
  }) {
    return LeaderboardState(
      isLoading: isLoading ?? this.isLoading,
      isLoadingMore: isLoadingMore ?? this.isLoadingMore,
      errorMessage: errorMessage,
      loadMoreError: loadMoreError,
      selectedCategory: selectedCategory ?? this.selectedCategory,
      cycleYear: cycleYear ?? this.cycleYear,
      items: items ?? this.items,
      currentPage: currentPage ?? this.currentPage,
      totalPages: totalPages ?? this.totalPages,
      total: total ?? this.total,
    );
  }
}

final leaderboardControllerProvider =
    StateNotifierProvider<LeaderboardController, LeaderboardState>((ref) {
  final userId = ref.watch(authControllerProvider.select((s) => s.session?.userId));
  final repo = ref.watch(leaderboardRepositoryProvider);
  final cycleYear = ref.watch(yearFilterProvider);
  return LeaderboardController(
    leaderboardRepository: repo,
    cycleYear: cycleYear,
    loadOnInit: userId != null,
  );
});

class LeaderboardController extends StateNotifier<LeaderboardState> {
  final LeaderboardRepository _leaderboardRepository;
  static const int _pageSize = 20;
  int _requestSeq = 0;

  LeaderboardController({
    required LeaderboardRepository leaderboardRepository,
    int? cycleYear,
    LeaderboardState? initialState,
    bool loadOnInit = true,
  })  : _leaderboardRepository = leaderboardRepository,
        super(
          initialState ??
              LeaderboardState(
                isLoading: false,
                cycleYear: cycleYear ?? DateTime.now().year,
              ),
        ) {
    if (loadOnInit) {
      loadLeaderboard(state.selectedCategory);
    }
  }

  Future<void> changeCategory(String category) async {
    if (state.selectedCategory == category && state.items.isNotEmpty) return;
    state = state.copyWith(
      selectedCategory: category,
      items: const [],
      currentPage: 1,
      totalPages: 1,
      total: 0,
      errorMessage: null,
      loadMoreError: null,
    );
    await loadLeaderboard(category);
  }

  Future<void> loadLeaderboard(String category) async {
    final seq = ++_requestSeq;
    state = state.copyWith(
      isLoading: true,
      isLoadingMore: false,
      errorMessage: null,
      loadMoreError: null,
      selectedCategory: category,
    );

    try {
      final pageData = await _leaderboardRepository.getLeaderboard(
        category: category,
        cycleYear: state.cycleYear,
        page: 1,
        pageSize: _pageSize,
      );
      if (!mounted || seq != _requestSeq) return;
      state = state.copyWith(
        isLoading: false,
        items: pageData.items,
        currentPage: pageData.page,
        totalPages: pageData.totalPages,
        total: pageData.total,
      );
    } on ApiException catch (e) {
      if (!mounted || seq != _requestSeq) return;
      state = state.copyWith(
        isLoading: false,
        errorMessage: e.message,
      );
    } catch (_) {
      if (!mounted || seq != _requestSeq) return;
      state = state.copyWith(
        isLoading: false,
        errorMessage: 'Could not load leaderboard data.',
      );
    }
  }

  Future<void> loadMore() async {
    if (state.isLoading || state.isLoadingMore || !state.hasMore) return;
    final seq = _requestSeq;
    final nextPage = state.currentPage + 1;
    state = state.copyWith(isLoadingMore: true, loadMoreError: null);

    try {
      final pageData = await _leaderboardRepository.getLeaderboard(
        category: state.selectedCategory,
        cycleYear: state.cycleYear,
        page: nextPage,
        pageSize: _pageSize,
      );
      if (!mounted || seq != _requestSeq) return;

      // Deduplicate by rank + profileId/name while preserving rank order
      final seen = <String>{
        for (final item in state.items)
          '${item.rank}:${item.volunteerProfileId ?? item.volunteerName}'
      };
      final merged = [...state.items];
      for (final item in pageData.items) {
        final key =
            '${item.rank}:${item.volunteerProfileId ?? item.volunteerName}';
        if (seen.add(key)) {
          merged.add(item);
        }
      }

      state = state.copyWith(
        isLoadingMore: false,
        items: merged,
        currentPage: pageData.page,
        totalPages: pageData.totalPages,
        total: pageData.total,
      );
    } on ApiException catch (e) {
      if (!mounted || seq != _requestSeq) return;
      state = state.copyWith(
        isLoadingMore: false,
        loadMoreError: e.message,
      );
    } catch (_) {
      if (!mounted || seq != _requestSeq) return;
      state = state.copyWith(
        isLoadingMore: false,
        loadMoreError: 'Failed to load more rankings.',
      );
    }
  }

  Future<void> refresh() async {
    await loadLeaderboard(state.selectedCategory);
  }
}
