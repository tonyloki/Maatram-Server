import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maatram_mobile/core/models/leaderboard_model.dart';
import 'package:maatram_mobile/core/network/api_client.dart';
import 'package:maatram_mobile/core/state/year_filter_provider.dart';
import 'package:maatram_mobile/features/leaderboard/data/leaderboard_repository.dart';
import 'package:maatram_mobile/features/leaderboard/presentation/leaderboard_screen.dart';
import 'package:maatram_mobile/features/leaderboard/state/leaderboard_controller.dart';

class _FakeLeaderboardRepository extends LeaderboardRepository {
  final List<Map<String, dynamic>> calls = [];
  bool failNext = false;
  int totalItems = 45;

  _FakeLeaderboardRepository() : super(apiClient: ApiClient());

  @override
  Future<LeaderboardPageModel> getLeaderboard({
    String category = 'overall',
    int? cycleYear,
    int page = 1,
    int pageSize = 20,
  }) async {
    calls.add({
      'category': category,
      'cycleYear': cycleYear,
      'page': page,
      'pageSize': pageSize,
    });
    if (failNext) {
      failNext = false;
      throw const ApiException(statusCode: 500, code: 'ERR', message: 'Backend unavailable');
    }

    final year = cycleYear ?? DateTime.now().year;
    final startRank = (page - 1) * pageSize + 1;
    final endRank = (page * pageSize).clamp(0, totalItems);
    final items = <LeaderboardItemModel>[];

    // Include an intentional duplicate on page 2 to test deduplication
    if (page == 2 && totalItems >= 20) {
      items.add(
        LeaderboardItemModel(
          rank: 19,
          volunteerProfileId: 'vp-$year-19',
          volunteerName: 'Volunteer $year #19',
          category: 'STUDENT',
          points: 1000 - 19,
          eventsAttended: 3,
          totalHours: 6.0,
        ),
      );
    }

    for (int r = startRank; r <= endRank; r++) {
      final isAnon = r % 4 == 0;
      items.add(
        LeaderboardItemModel(
          rank: r,
          volunteerProfileId: isAnon ? null : 'vp-$year-$r',
          volunteerName: isAnon ? 'Anonymous Volunteer' : 'Volunteer $year #$r',
          category: 'STUDENT',
          points: 1000 - r,
          eventsAttended: 3,
          totalHours: 6.0,
          isAnonymous: isAnon,
        ),
      );
    }

    final totalPages = (totalItems / pageSize).ceil().clamp(1, 999);
    return LeaderboardPageModel(
      cycleYear: year,
      category: category.toUpperCase(),
      items: items,
      total: totalItems,
      page: page,
      pageSize: pageSize,
      totalPages: totalPages,
    );
  }
}

class _TestYearFilterNotifier extends YearFilterNotifier {
  _TestYearFilterNotifier(int initialYear)
      : super(apiClient: ApiClient(), initialYear: initialYear);

  @override
  Future<void> setYear(int year) async {
    state = year;
  }
}

void main() {
  test('pagination, deduplication, final-page guard, and refresh work correctly', () async {
    final repo = _FakeLeaderboardRepository();
    final ctrl = LeaderboardController(
      leaderboardRepository: repo,
      cycleYear: 2026,
      loadOnInit: false,
    );

    await ctrl.loadLeaderboard('OVERALL');
    expect(ctrl.state.currentPage, 1);
    expect(ctrl.state.totalPages, 3);
    expect(ctrl.state.items.length, 20);
    expect(ctrl.state.hasMore, isTrue);
    expect(repo.calls.last['cycleYear'], 2026);
    expect(ctrl.state.items[3].volunteerName, 'Anonymous Volunteer');
    expect(ctrl.state.items[3].isAnonymous, isTrue);

    await ctrl.loadMore();
    expect(ctrl.state.currentPage, 2);
    expect(ctrl.state.items.length, 40); // duplicate rank 20 was deduplicated
    expect(ctrl.state.hasMore, isTrue);

    await ctrl.loadMore();
    expect(ctrl.state.currentPage, 3);
    expect(ctrl.state.items.length, 45);
    expect(ctrl.state.hasMore, isFalse);

    // Final page guard: subsequent loadMore() must not issue a 4th API call
    final callsBefore = repo.calls.length;
    await ctrl.loadMore();
    expect(repo.calls.length, callsBefore);

    // Pull-to-refresh resets to page 1
    await ctrl.refresh();
    expect(ctrl.state.currentPage, 1);
    expect(ctrl.state.items.length, 20);
  });

  test('error state and retry recovery work without swallowing failures', () async {
    final repo = _FakeLeaderboardRepository()..failNext = true;
    final ctrl = LeaderboardController(
      leaderboardRepository: repo,
      cycleYear: 2026,
      loadOnInit: false,
    );

    await ctrl.loadLeaderboard('OVERALL');
    expect(ctrl.state.errorMessage, 'Backend unavailable');
    expect(ctrl.state.items, isEmpty);

    await ctrl.refresh();
    expect(ctrl.state.errorMessage, isNull);
    expect(ctrl.state.items.length, 20);
  });

  testWidgets('LeaderboardScreen renders year filter, load-more, and error retry', (tester) async {
    final repo = _FakeLeaderboardRepository()..totalItems = 25;
    final container = ProviderContainer(
      overrides: [
        leaderboardRepositoryProvider.overrideWithValue(repo),
        yearFilterProvider.overrideWith((ref) => _TestYearFilterNotifier(2026)),
        leaderboardControllerProvider.overrideWith((ref) {
          final year = ref.watch(yearFilterProvider);
          return LeaderboardController(
            leaderboardRepository: repo,
            cycleYear: year,
            loadOnInit: true,
          );
        }),
      ],
    );
    addTearDown(container.dispose);

    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: const MaterialApp(home: LeaderboardScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Recognizing dedication in 2026.'), findsOneWidget);
    expect(find.text('Anonymous Volunteer'), findsWidgets);

    // Scroll down to Load More button and tap it
    await tester.drag(find.byType(ListView), const Offset(0, -2500));
    await tester.pumpAndSettle();
    expect(find.text('Load More (20 of 25)'), findsOneWidget);

    await tester.tap(find.text('Load More (20 of 25)'));
    await tester.pumpAndSettle();
    await tester.drag(find.byType(ListView), const Offset(0, -1000));
    await tester.pumpAndSettle();
    expect(find.text('Showing all 25 ranked volunteers for 2026'), findsOneWidget);

    // Changing year resets pagination to page 1 for 2025
    await container.read(yearFilterProvider.notifier).setYear(2025);
    await tester.pumpAndSettle();
    expect(find.text('Recognizing dedication in 2025.'), findsOneWidget);
    expect(container.read(leaderboardControllerProvider).currentPage, 1);
    await tester.drag(find.byType(ListView), const Offset(0, -2500));
    await tester.pumpAndSettle();
    expect(find.text('Load More (20 of 25)'), findsOneWidget);
  });
}
