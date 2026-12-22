import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:maatram_mobile/core/models/achievement_model.dart';
import 'package:maatram_mobile/core/models/notification_model.dart';
import 'package:maatram_mobile/features/gamification/data/gamification_repository.dart';
import 'package:maatram_mobile/features/gamification/presentation/achievement_detail_screen.dart';
import 'package:maatram_mobile/features/gamification/presentation/achievements_screen.dart';
import 'package:maatram_mobile/features/more/presentation/notification_details_screen.dart';
import 'package:mocktail/mocktail.dart';

class MockGamificationRepository extends Mock
    implements GamificationRepository {}

VolunteerAchievementsModel _build19BadgesModel() {
  final specs = [
    ('BDG-01', 'First Spark', 'Getting Started & Onboarding', 'STARTER', 'assets/badges/01_first_spark_starter.png', true, 1.0, 1.0, 100.0),
    ('BDG-02', 'Icebreaker', 'Getting Started & Onboarding', 'STARTER', 'assets/badges/02_icebreaker_starter.png', true, 1.0, 1.0, 100.0),
    ('BDG-03', 'Verified Changemaker', 'Getting Started & Onboarding', 'BRONZE', 'assets/badges/03_verified_changemaker_bronze.png', false, 3.0, 5.0, 60.0),
    ('BDG-04', 'Helping Hand', 'Volunteer Hours Milestones', 'BRONZE', 'assets/badges/04_helping_hand_bronze.png', false, 3.0, 10.0, 30.0),
    ('BDG-05', 'Heart of Gold', 'Volunteer Hours Milestones', 'SILVER', 'assets/badges/05_heart_of_gold_silver.png', false, 3.0, 25.0, 12.0),
    ('BDG-06', 'Dedicated Pillar', 'Volunteer Hours Milestones', 'GOLD', 'assets/badges/06_dedicated_pillar_gold.png', false, 0.0, 50.0, 0.0),
    ('BDG-07', 'Century Servant', 'Volunteer Hours Milestones', 'PLATINUM', 'assets/badges/07_century_servant_platinum.png', false, 0.0, 100.0, 0.0),
    ('BDG-08', 'Point Collector', 'Points & Leaderboard', 'BRONZE', 'assets/badges/08_point_collector_bronze.png', false, 50.0, 200.0, 25.0),
    ('BDG-09', 'Momentum Maker', 'Points & Leaderboard', 'SILVER', 'assets/badges/09_momentum_maker_silver.png', false, 50.0, 500.0, 10.0),
    ('BDG-10', 'Top 10 Trailblazer', 'Points & Leaderboard', 'GOLD', 'assets/badges/10_top_10_trailblazer_gold.png', false, 0.0, 10.0, 0.0),
    ('BDG-11', 'Impact Champion', 'Points & Leaderboard', 'PLATINUM', 'assets/badges/11_impact_champion_platinum.png', false, 0.0, 1.0, 0.0),
    ('BDG-12', 'Steady Stepper', 'Consistency & Streaks', 'BRONZE', 'assets/badges/12_steady_stepper_bronze.png', false, 1.0, 3.0, 33.3),
    ('BDG-13', 'Unstoppable', 'Consistency & Streaks', 'SILVER', 'assets/badges/13_unstoppable_silver.png', false, 1.0, 6.0, 16.7),
    ('BDG-14', 'Evergreen Volunteer', 'Consistency & Streaks', 'GOLD', 'assets/badges/14_evergreen_volunteer_gold.png', false, 1.0, 12.0, 8.3),
    ('BDG-15', "Mentor's Touch", 'Event & Role Specific', 'SILVER', 'assets/badges/15_mentors_touch_silver.png', false, 0.0, 3.0, 0.0),
    ('BDG-16', 'Event Dynamo', 'Event & Role Specific', 'SILVER', 'assets/badges/16_event_dynamo_silver.png', false, 1.0, 3.0, 33.3),
    ('BDG-17', 'Early Bird', 'Event & Role Specific', 'BRONZE', 'assets/badges/17_early_bird_bronze.png', false, 0.0, 3.0, 0.0),
    ('BDG-18', 'Campus Connector', 'Event & Role Specific', 'GOLD', 'assets/badges/18_campus_connector_gold.png', false, 1.0, 3.0, 33.3),
    ('BDG-19', 'Corporate Catalyst', 'Event & Role Specific', 'GOLD', 'assets/badges/19_corporate_catalyst_gold.png', false, 0.0, 3.0, 0.0),
  ];

  final items = specs
      .map(
        (s) => AchievementModel(
          id: s.$1,
          code: s.$1,
          title: s.$2,
          description: 'Criteria for ${s.$2}',
          iconUrl: s.$5,
          category: s.$3,
          tier: s.$4,
          criteriaType: 'TOTAL_HOURS',
          criteriaThreshold: s.$8,
          targetUnit: 'Units',
          evaluationScope: 'LIFETIME',
          isActive: true,
          isEarned: s.$6,
          awardedAt: s.$6 ? DateTime(2026, 12, 1) : null,
          currentValue: s.$7,
          progressPercent: s.$9,
        ),
      )
      .toList();

  return VolunteerAchievementsModel(
    items: items,
    totalEarned: 2,
    totalAvailable: 19,
    categories: const [
      'Getting Started & Onboarding',
      'Volunteer Hours Milestones',
      'Points & Leaderboard',
      'Consistency & Streaks',
      'Event & Role Specific',
    ],
  );
}

void main() {
  testWidgets(
    'AchievementsScreen displays all 5 categories, 19 badges, progress, and details modal',
    (WidgetTester tester) async {
      final mockRepo = MockGamificationRepository();
      when(() => mockRepo.getAchievements(cycleYear: any(named: 'cycleYear')))
          .thenAnswer((_) async => _build19BadgesModel());

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            gamificationRepositoryProvider.overrideWithValue(mockRepo),
          ],
          child: const MaterialApp(home: AchievementsScreen()),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('2 of 19 Badges Unlocked'), findsOneWidget);
      expect(find.text('Getting Started & Onboarding'), findsOneWidget);
      expect(find.text('First Spark'), findsOneWidget);
      expect(find.text('3 / 5 Units'), findsOneWidget);

      // Tap a badge card to open AchievementDetailsModal
      await tester.ensureVisible(find.text('First Spark'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('First Spark'));
      await tester.pumpAndSettle();
      expect(find.text('Unlocked'), findsOneWidget);
      expect(find.text('Share Achievement'), findsOneWidget);
    },
  );

  for (final width in [320.0, 360.0, 390.0, 430.0, 768.0]) {
    testWidgets(
      'AchievementsScreen renders without overflow at ${width.toInt()}dp width',
      (WidgetTester tester) async {
        tester.view.physicalSize = Size(width, 844);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final mockRepo = MockGamificationRepository();
        when(() => mockRepo.getAchievements(cycleYear: any(named: 'cycleYear')))
            .thenAnswer((_) async => _build19BadgesModel());

        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              gamificationRepositoryProvider.overrideWithValue(mockRepo),
            ],
            child: const MaterialApp(home: AchievementsScreen()),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('2 of 19 Badges Unlocked'), findsOneWidget);
      },
    );
  }

  testWidgets('AchievementsScreen displays error and retry state cleanly',
      (WidgetTester tester) async {
    final mockRepo = MockGamificationRepository();
    when(() => mockRepo.getAchievements(cycleYear: any(named: 'cycleYear')))
        .thenThrow(Exception('Network error'));

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          gamificationRepositoryProvider.overrideWithValue(mockRepo),
        ],
        child: const MaterialApp(home: AchievementsScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Unable to load achievements right now.'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
  });

  testWidgets(
      'Deep link /achievements/:id renders badge details and handles invalid badge ID',
      (WidgetTester tester) async {
    final mockRepo = MockGamificationRepository();
    final sampleBadge = _build19BadgesModel().items.first;
    when(() => mockRepo.getAchievementDetail('bdg-01-uuid'))
        .thenAnswer((_) async => sampleBadge);
    when(() => mockRepo.getAchievementDetail('invalid-id'))
        .thenAnswer((_) async => null);

    final router = GoRouter(
      initialLocation: '/achievements/bdg-01-uuid',
      routes: [
        GoRoute(
          path: '/achievements',
          builder: (_, __) => const AchievementsScreen(),
        ),
        GoRoute(
          path: '/achievements/:id',
          builder: (_, state) => AchievementDetailScreen(
              badgeId: state.pathParameters['id'] ?? ''),
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          gamificationRepositoryProvider.overrideWithValue(mockRepo),
        ],
        child: MaterialApp.router(routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Badge Details'), findsOneWidget);
    expect(find.text('First Spark'), findsOneWidget);
    expect(find.text('Unlocked'), findsOneWidget);

    // Navigate to invalid badge ID -> error state
    router.go('/achievements/invalid-id');
    await tester.pumpAndSettle();
    expect(find.text('Badge not found.'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
  });

  testWidgets(
      'NotificationDetailsScreen shows View Badge and navigates to /achievements/:id',
      (tester) async {
    final mockRepo = MockGamificationRepository();
    final model = _build19BadgesModel();
    when(() => mockRepo.getAchievementDetail('BDG-01',
            cycleYear: any(named: 'cycleYear')))
        .thenAnswer((_) async => model.items.first);

    final notif = NotificationModel(
      id: 'n-1',
      userId: 'u-1',
      title: 'Badge Unlocked: First Spark',
      message: 'Congratulations! You earned First Spark.',
      type: 'ACHIEVEMENT_UNLOCKED',
      actionUrl: '/achievements/BDG-01',
      isRead: false,
      createdAt: DateTime(2026, 4, 10, 12, 0),
    );

    final router = GoRouter(
      initialLocation: '/notifications/n-1',
      routes: [
        GoRoute(
          path: '/notifications/:id',
          builder: (_, state) => NotificationDetailsScreen(
            notificationId: state.pathParameters['id'] ?? '',
            notification: notif,
          ),
        ),
        GoRoute(
          path: '/achievements/:id',
          builder: (_, state) => AchievementDetailScreen(
              badgeId: state.pathParameters['id'] ?? ''),
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          gamificationRepositoryProvider.overrideWithValue(mockRepo),
        ],
        child: MaterialApp.router(routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('View Badge'), findsOneWidget);
    await tester.tap(find.text('View Badge'));
    await tester.pumpAndSettle();

    expect(find.text('Badge Details'), findsOneWidget);
    expect(find.text('First Spark'), findsOneWidget);
  });
}
