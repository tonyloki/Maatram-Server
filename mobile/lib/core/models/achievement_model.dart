import 'package:intl/intl.dart';
import 'package:meta/meta.dart';

double _parseDouble(dynamic value, [double defaultValue = 0.0]) {
  if (value == null) return defaultValue;
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value) ?? defaultValue;
  return defaultValue;
}

int _parseInt(dynamic value, [int defaultValue = 0]) {
  if (value == null) return defaultValue;
  if (value is num) return value.toInt();
  if (value is String) {
    return int.tryParse(value) ??
        (double.tryParse(value)?.toInt() ?? defaultValue);
  }
  return defaultValue;
}

const Map<String, String> _badgeAssetByCode = {
  'BDG-01': 'assets/badges/01_first_spark_starter.png',
  'BDG-02': 'assets/badges/02_icebreaker_starter.png',
  'BDG-03': 'assets/badges/03_verified_changemaker_bronze.png',
  'BDG-04': 'assets/badges/04_helping_hand_bronze.png',
  'BDG-05': 'assets/badges/05_heart_of_gold_silver.png',
  'BDG-06': 'assets/badges/06_dedicated_pillar_gold.png',
  'BDG-07': 'assets/badges/07_century_servant_platinum.png',
  'BDG-08': 'assets/badges/08_point_collector_bronze.png',
  'BDG-09': 'assets/badges/09_momentum_maker_silver.png',
  'BDG-10': 'assets/badges/10_top_10_trailblazer_gold.png',
  'BDG-11': 'assets/badges/11_impact_champion_platinum.png',
  'BDG-12': 'assets/badges/12_steady_stepper_bronze.png',
  'BDG-13': 'assets/badges/13_unstoppable_silver.png',
  'BDG-14': 'assets/badges/14_evergreen_volunteer_gold.png',
  'BDG-15': 'assets/badges/15_mentors_touch_silver.png',
  'BDG-16': 'assets/badges/16_event_dynamo_silver.png',
  'BDG-17': 'assets/badges/17_early_bird_bronze.png',
  'BDG-18': 'assets/badges/18_campus_connector_gold.png',
  'BDG-19': 'assets/badges/19_corporate_catalyst_gold.png',
};

/// Models an achievement badge definition, earned status, and real progress.
@immutable
class AchievementModel {
  final String id;
  final String code;
  final String title;
  final String description;
  final String iconUrl;
  final String category;
  final String tier;
  final String criteriaType;
  final double criteriaThreshold;
  final String targetUnit;
  final String evaluationScope;
  final Map<String, dynamic> criteriaConfig;
  final int sortOrder;
  final bool isActive;
  final bool isEarned;
  final DateTime? awardedAt;
  final String? awardId;
  final String? awardStatus;
  final String? evaluationPeriod;
  final double? achievementValue;
  final double currentValue;
  final double progressPercent;
  final Map<String, dynamic> evidenceMetadata;

  const AchievementModel({
    required this.id,
    required this.code,
    required this.title,
    required this.description,
    required this.iconUrl,
    required this.category,
    this.tier = 'BRONZE',
    required this.criteriaType,
    required this.criteriaThreshold,
    this.targetUnit = 'Count',
    this.evaluationScope = 'LIFETIME',
    this.criteriaConfig = const {},
    this.sortOrder = 0,
    required this.isActive,
    this.isEarned = false,
    this.awardedAt,
    this.awardId,
    this.awardStatus,
    this.evaluationPeriod,
    this.achievementValue,
    this.currentValue = 0.0,
    this.progressPercent = 0.0,
    this.evidenceMetadata = const {},
  });

  factory AchievementModel.fromJson(Map<String, dynamic> json) {
    return AchievementModel(
      id: json['id']?.toString() ?? '',
      code: json['code']?.toString() ?? '',
      title: json['title']?.toString() ?? 'Badge',
      description: json['description']?.toString() ?? '',
      iconUrl: json['icon_url']?.toString() ?? '',
      category: json['category']?.toString() ?? 'GENERAL',
      tier: json['tier']?.toString() ?? 'BRONZE',
      criteriaType: json['criteria_type']?.toString() ?? 'TOTAL_HOURS',
      criteriaThreshold: _parseDouble(json['criteria_threshold'], 0.0),
      targetUnit: json['target_unit']?.toString() ?? 'Count',
      evaluationScope: json['evaluation_scope']?.toString() ?? 'LIFETIME',
      criteriaConfig: (json['criteria_config'] as Map<String, dynamic>?) ??
          const <String, dynamic>{},
      sortOrder: _parseInt(json['sort_order'], 0),
      isActive: json['is_active'] as bool? ?? true,
      isEarned: json['is_earned'] as bool? ?? false,
      awardedAt: json['awarded_at'] != null
          ? DateTime.tryParse(json['awarded_at'] as String)
          : null,
      awardId: json['award_id']?.toString(),
      awardStatus: json['award_status']?.toString(),
      evaluationPeriod: json['evaluation_period']?.toString(),
      achievementValue: json['achievement_value'] != null
          ? _parseDouble(json['achievement_value'], 0.0)
          : null,
      currentValue: _parseDouble(json['current_value'], 0.0),
      progressPercent: _parseDouble(json['progress_percent'], 0.0),
      evidenceMetadata:
          (json['evidence_metadata'] as Map<String, dynamic>?) ??
              const <String, dynamic>{},
    );
  }

  /// Resolves the local bundled mentor artwork PNG path.
  String get localAssetPath {
    if (iconUrl.startsWith('assets/badges/')) {
      return iconUrl;
    }
    return _badgeAssetByCode[code] ?? 'assets/badges/01_first_spark_starter.png';
  }

  bool get isInProgress => !isEarned && progressPercent > 0.0;

  bool get isLifetimeScope =>
      evaluationScope == 'LIFETIME' || evaluationScope == 'ROLLING_PERIOD';

  String get formattedScopeLabel {
    switch (evaluationScope) {
      case 'LIFETIME':
        return 'Lifetime';
      case 'CALENDAR_YEAR':
        return 'Annual';
      case 'QUARTER':
        return 'Quarterly';
      case 'MONTH':
        return 'Monthly';
      case 'ROLLING_PERIOD':
        return 'Streak';
      default:
        return evaluationScope;
    }
  }

  String get formattedTierLabel {
    if (tier.isEmpty) return 'Bronze';
    return tier[0].toUpperCase() + tier.substring(1).toLowerCase();
  }

  String get formattedProgressText {
    if (criteriaType == 'LEADERBOARD_RANK') {
      if (isEarned) {
        return 'Achieved Rank #${achievementValue?.toInt() ?? criteriaThreshold.toInt()}';
      }
      if (currentValue > 0) {
        return 'Current Rank #${currentValue.toInt()} (Target Top ${criteriaThreshold.toInt()})';
      }
      return 'Target: Top ${criteriaThreshold.toInt()}';
    }
    final cur = currentValue == currentValue.roundToDouble()
        ? currentValue.toInt().toString()
        : currentValue.toStringAsFixed(1);
    final tgt = criteriaThreshold == criteriaThreshold.roundToDouble()
        ? criteriaThreshold.toInt().toString()
        : criteriaThreshold.toStringAsFixed(1);
    return '$cur / $tgt $targetUnit';
  }

  String get formattedAwardedDate {
    if (awardedAt == null) return '';
    return DateFormat('d MMM yyyy').format(awardedAt!.toLocal());
  }
}

/// Collection of achievements for a volunteer
@immutable
class VolunteerAchievementsModel {
  final List<AchievementModel> items;
  final int totalEarned;
  final int totalAvailable;
  final int? cycleYear;
  final List<String> categories;

  const VolunteerAchievementsModel({
    required this.items,
    required this.totalEarned,
    required this.totalAvailable,
    this.cycleYear,
    this.categories = const [],
  });

  factory VolunteerAchievementsModel.fromJson(Map<String, dynamic> json) {
    final list = (json['items'] as List<dynamic>?) ?? [];
    final cats = (json['categories'] as List<dynamic>?)
            ?.map((e) => e.toString())
            .toList() ??
        const <String>[];
    return VolunteerAchievementsModel(
      items: list
          .map((i) => AchievementModel.fromJson(i as Map<String, dynamic>))
          .toList(),
      totalEarned: _parseInt(json['total_earned'], 0),
      totalAvailable: _parseInt(json['total_available'], 0),
      cycleYear: json['cycle_year'] != null
          ? _parseInt(json['cycle_year'], 0)
          : null,
      categories: cats,
    );
  }
}
