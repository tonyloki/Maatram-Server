import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maatram_mobile/core/animations/motion_tokens.dart';
import 'package:maatram_mobile/core/models/event_model.dart';
import 'package:maatram_mobile/core/models/event_registration_model.dart';
import 'package:maatram_mobile/core/models/gamification_summary_model.dart';
import 'package:maatram_mobile/core/models/notification_model.dart';
import 'package:maatram_mobile/core/models/volunteer_profile_model.dart';
import 'package:maatram_mobile/core/network/api_client.dart';
import 'package:maatram_mobile/features/home/data/home_repository.dart';
import 'package:maatram_mobile/features/home/state/home_controller.dart';
import 'package:maatram_mobile/features/more/data/more_repository.dart';
import 'package:maatram_mobile/features/more/presentation/notifications_screen.dart';

class _FailingApiClient extends ApiClient {
  @override
  Future<Response<T>> get<T>(
    String path, {
    Map<String, dynamic>? queryParameters,
    Options? options,
    int maxRetries = 2,
  }) async {
    throw const ApiException(code: 'NETWORK_ERROR', message: 'Connection failed');
  }
}

class _FakeHomeRepo extends HomeRepository {
  bool failRegistrations = true;

  _FakeHomeRepo() : super(apiClient: ApiClient());

  @override
  Future<VolunteerProfileModel> getProfile() async => VolunteerProfileModel(
        id: 'vp1',
        userId: 'u1',
        firstName: 'Test',
        lastName: 'User',
        mobileNumber: '9999999999',
        age: 22,
        gender: 'MALE',
        category: 'STUDENT',
      );

  @override
  Future<GamificationSummaryModel> getGamificationSummary({int? cycleYear}) async =>
      GamificationSummaryModel.empty();

  @override
  Future<List<EventModel>> getUpcomingEvents({int limit = 10, int? cycleYear}) async => [];

  @override
  Future<int> getUnreadNotificationCount() async => 0;

  @override
  Future<Map<String, EventRegistrationModel>> getRegistrations({
    int limit = 20,
    int? cycleYear,
  }) async {
    if (failRegistrations) {
      throw const ApiException(code: 'SERVER_ERROR', message: 'Registrations failed');
    }
    return {};
  }
}

class _FakeMoreRepo extends MoreRepository {
  bool failInitial = false;
  int totalItems = 25;

  _FakeMoreRepo() : super(apiClient: ApiClient());

  @override
  Future<NotificationListModel?> getNotifications({
    bool unreadOnly = false,
    int page = 1,
    int limit = 20,
  }) async {
    if (failInitial) {
      throw const ApiException(code: 'TIMEOUT', message: 'Notifications unavailable');
    }
    final start = (page - 1) * limit;
    final end = (start + limit).clamp(0, totalItems);
    final items = <NotificationModel>[];
    for (var i = start; i < end; i++) {
      items.add(
        NotificationModel(
          id: 'notif-$i',
          userId: 'u1',
          title: 'Notification #$i',
          message: 'Body for notification $i',
          type: 'SYSTEM',
          isRead: i % 2 == 0,
          createdAt: DateTime(2026, 6, 1).subtract(Duration(minutes: i)),
        ),
      );
    }
    return NotificationListModel(
      items: items,
      total: totalItems,
      page: page,
      limit: limit,
      totalPages: (totalItems / limit).ceil(),
      unreadCount: 5,
    );
  }
}

void main() {
  test('HomeRepository.getRegistrations propagates errors instead of returning empty map', () async {
    final repo = HomeRepository(apiClient: _FailingApiClient());
    expect(
      () => repo.getRegistrations(cycleYear: 2026),
      throwsA(isA<ApiException>()),
    );
  });

  test('MoreRepository.getNotifications propagates errors instead of returning null', () async {
    final repo = MoreRepository(apiClient: _FailingApiClient());
    expect(
      () => repo.getNotifications(page: 1, limit: 20),
      throwsA(isA<ApiException>()),
    );
  });

  test('HomeController surfaces registrationsError and clears on retryRegistrations', () async {
    final repo = _FakeHomeRepo();
    final ctrl = HomeController(repository: repo, cycleYear: 2026, loadOnInit: false);

    await ctrl.loadAll();
    expect(ctrl.state.registrationsError, isNotNull);

    repo.failRegistrations = false;
    await ctrl.retryRegistrations();
    expect(ctrl.state.registrationsError, isNull);
  });

  testWidgets('NotificationsScreen supports pagination, error retry, and reduced motion', (tester) async {
    final repo = _FakeMoreRepo()..failInitial = true;
    await tester.pumpWidget(
      ProviderScope(
        overrides: [moreRepositoryProvider.overrideWithValue(repo)],
        child: const MaterialApp(home: NotificationsScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Unable to load notifications'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);

    repo.failInitial = false;
    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();

    expect(find.text('Notification #0'), findsOneWidget);
    await tester.drag(find.byType(ListView), const Offset(0, -3000));
    await tester.pumpAndSettle();
    expect(find.text('Load More (20 of 25)'), findsOneWidget);

    await tester.tap(find.text('Load More (20 of 25)'));
    await tester.pumpAndSettle();
    await tester.drag(find.byType(ListView), const Offset(0, -1000));
    await tester.pumpAndSettle();
    expect(find.text('Showing all 25 notifications'), findsOneWidget);
  });

  testWidgets('MaatramMotion.isReducedMotion respects MediaQuery.disableAnimations', (tester) async {
    bool? observed;
    await tester.pumpWidget(
      MediaQuery(
        data: const MediaQueryData(disableAnimations: true),
        child: Builder(
          builder: (context) {
            observed = MaatramMotion.isReducedMotion(context);
            return const SizedBox.shrink();
          },
        ),
      ),
    );
    expect(observed, isTrue);
  });
}
