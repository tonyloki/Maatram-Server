import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maatram_mobile/core/models/achievement_model.dart';
import 'package:maatram_mobile/features/gamification/data/gamification_repository.dart';
import 'package:maatram_mobile/features/gamification/presentation/achievements_screen.dart';
import 'package:mocktail/mocktail.dart';

class _MockRepo extends Mock implements GamificationRepository {}

VolunteerAchievementsModel _sample19Badges() {
  final specs = [
    ('BDG-01', 'First Spark', 'Getting Started & Onboarding', 'STARTER', 'assets/badges/01_first_spark_starter.png', true, 1.0, 1.0, 100.0, 'Profile'),
    ('BDG-02', 'Icebreaker', 'Getting Started & Onboarding', 'STARTER', 'assets/badges/02_icebreaker_starter.png', true, 1.0, 1.0, 100.0, 'Events'),
    ('BDG-03', 'Verified Changemaker', 'Getting Started & Onboarding', 'BRONZE', 'assets/badges/03_verified_changemaker_bronze.png', false, 3.5, 5.0, 70.0, 'Hours'),
    ('BDG-04', 'Helping Hand', 'Volunteer Hours Milestones', 'BRONZE', 'assets/badges/04_helping_hand_bronze.png', false, 3.5, 10.0, 35.0, 'Hours'),
    ('BDG-05', 'Heart of Gold', 'Volunteer Hours Milestones', 'SILVER', 'assets/badges/05_heart_of_gold_silver.png', false, 3.5, 25.0, 14.0, 'Hours'),
    ('BDG-06', 'Dedicated Pillar', 'Volunteer Hours Milestones', 'GOLD', 'assets/badges/06_dedicated_pillar_gold.png', false, 0.0, 50.0, 0.0, 'Hours'),
    ('BDG-07', 'Century Servant', 'Volunteer Hours Milestones', 'PLATINUM', 'assets/badges/07_century_servant_platinum.png', false, 0.0, 100.0, 0.0, 'Hours'),
    ('BDG-08', 'Point Collector', 'Points & Leaderboard', 'BRONZE', 'assets/badges/08_point_collector_bronze.png', false, 90.0, 200.0, 45.0, 'Points'),
    ('BDG-09', 'Momentum Maker', 'Points & Leaderboard', 'SILVER', 'assets/badges/09_momentum_maker_silver.png', false, 90.0, 500.0, 18.0, 'Points'),
    ('BDG-10', 'Top 10 Trailblazer', 'Points & Leaderboard', 'GOLD', 'assets/badges/10_top_10_trailblazer_gold.png', false, 0.0, 10.0, 0.0, 'Rank (Top 10)'),
    ('BDG-11', 'Impact Champion', 'Points & Leaderboard', 'PLATINUM', 'assets/badges/11_impact_champion_platinum.png', false, 0.0, 1.0, 0.0, 'Rank (Top #1)'),
    ('BDG-12', 'Steady Stepper', 'Consistency & Streaks', 'BRONZE', 'assets/badges/12_steady_stepper_bronze.png', false, 2.0, 3.0, 66.7, 'Months'),
    ('BDG-13', 'Unstoppable', 'Consistency & Streaks', 'SILVER', 'assets/badges/13_unstoppable_silver.png', false, 2.0, 6.0, 33.3, 'Months'),
    ('BDG-14', 'Evergreen Volunteer', 'Consistency & Streaks', 'GOLD', 'assets/badges/14_evergreen_volunteer_gold.png', false, 2.0, 12.0, 16.7, 'Months'),
    ('BDG-15', "Mentor's Touch", 'Event & Role Specific', 'SILVER', 'assets/badges/15_mentors_touch_silver.png', false, 1.0, 3.0, 33.3, 'Events'),
    ('BDG-16', 'Event Dynamo', 'Event & Role Specific', 'SILVER', 'assets/badges/16_event_dynamo_silver.png', false, 2.0, 3.0, 66.7, 'Categories'),
    ('BDG-17', 'Early Bird', 'Event & Role Specific', 'BRONZE', 'assets/badges/17_early_bird_bronze.png', false, 1.0, 3.0, 33.3, 'Sign-ups'),
    ('BDG-18', 'Campus Connector', 'Event & Role Specific', 'GOLD', 'assets/badges/18_campus_connector_gold.png', false, 1.0, 3.0, 33.3, 'Events'),
    ('BDG-19', 'Corporate Catalyst', 'Event & Role Specific', 'GOLD', 'assets/badges/19_corporate_catalyst_gold.png', false, 0.0, 3.0, 0.0, 'Events'),
  ];

  final items = specs
      .map((s) => AchievementModel(
            id: s.$1,
            code: s.$1,
            title: s.$2,
            description: 'Complete criteria for ${s.$2}',
            iconUrl: s.$5,
            category: s.$3,
            tier: s.$4,
            criteriaType: s.$1 == 'BDG-10' || s.$1 == 'BDG-11' ? 'LEADERBOARD_RANK' : 'TOTAL_HOURS',
            criteriaThreshold: s.$8,
            targetUnit: s.$10,
            evaluationScope: s.$1 == 'BDG-10' ? 'QUARTER' : (s.$1 == 'BDG-11' ? 'MONTH' : 'LIFETIME'),
            isActive: true,
            isEarned: s.$6,
            awardedAt: s.$6 ? DateTime(2026, 12, 15) : null,
            currentValue: s.$7,
            progressPercent: s.$9,
          ))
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

Future<void> _savePng(WidgetTester tester, GlobalKey key, String path) async {
  await tester.runAsync(() async {
    final boundary = key.currentContext!.findRenderObject() as RenderRepaintBoundary;
    final image = await boundary.toImage(pixelRatio: 2.0);
    final byteData = await image.toByteData(format: ui.ImageByteFormat.png);
    final file = File(path);
    await file.parent.create(recursive: true);
    await file.writeAsBytes(byteData!.buffer.asUint8List());
  });
}

void main() {
  testWidgets('Capture screenshots of Achievements UI states', (tester) async {
    tester.view.physicalSize = const Size(390 * 2, 844 * 2);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final repo = _MockRepo();
    when(() => repo.getAchievements(cycleYear: any(named: 'cycleYear')))
        .thenAnswer((_) async => _sample19Badges());

    final key = GlobalKey();
    await tester.pumpWidget(
      ProviderScope(
        overrides: [gamificationRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          home: RepaintBoundary(key: key, child: const AchievementsScreen()),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await _savePng(tester, key, '../docs/audits/badge-system/screenshots/01_achievements_top.png');

    // Scroll down to capture lower categories
    await tester.drag(find.byType(ListView), const Offset(0, -650));
    await tester.pumpAndSettle();
    await _savePng(tester, key, '../docs/audits/badge-system/screenshots/02_achievements_categories.png');

    // Open badge details modal
    await tester.drag(find.byType(ListView), const Offset(0, 650));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('First Spark'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('First Spark'));
    await tester.pumpAndSettle();
    await _savePng(tester, key, '../docs/audits/badge-system/screenshots/03_badge_details_modal.png');
  });
}
