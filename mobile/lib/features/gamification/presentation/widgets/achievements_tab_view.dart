import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../../core/models/achievement_model.dart';
import '../../../../core/state/year_filter_provider.dart';
import '../../../../core/theme/colors.dart';
import '../../../../core/theme/radii.dart';
import '../../../../core/theme/spacing.dart';
import '../../../../core/theme/typography.dart';
import '../../../../core/widgets/feedback/skeleton_loader.dart';
import '../../data/gamification_repository.dart';
import '../achievement_details_modal.dart';
import 'badge_artwork_widget.dart';

/// Reusable category-wise digital badge collection view used by both
/// the Volunteer Profile Achievements tab and the standalone Achievements screen.
class AchievementsTabView extends ConsumerStatefulWidget {
  const AchievementsTabView({super.key});

  @override
  ConsumerState<AchievementsTabView> createState() =>
      _AchievementsTabViewState();
}

class _AchievementsTabViewState extends ConsumerState<AchievementsTabView>
    with WidgetsBindingObserver {
  VolunteerAchievementsModel? _achievements;
  bool _isLoading = true;
  String? _errorMessage;
  int? _selectedYear;

  static const List<String> _defaultCategoryOrder = [
    'Getting Started & Onboarding',
    'Volunteer Hours Milestones',
    'Points & Leaderboard',
    'Consistency & Streaks',
    'Event & Role Specific',
  ];

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _selectedYear = ref.read(yearFilterProvider);
    _loadAchievements();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && mounted) {
      _loadAchievements();
    }
  }

  Future<void> _loadAchievements() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });
    try {
      final repo = ref.read(gamificationRepositoryProvider);
      final data = await repo.getAchievements(cycleYear: _selectedYear);
      if (!mounted) return;
      setState(() {
        _achievements = data;
        _isLoading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = 'Unable to load achievements right now.';
        _isLoading = false;
      });
    }
  }

  Color _tierColor(String tier) {
    switch (tier.toUpperCase()) {
      case 'STARTER':
        return const Color(0xFF0284C7);
      case 'BRONZE':
        return const Color(0xFFB45309);
      case 'SILVER':
        return const Color(0xFF475569);
      case 'GOLD':
        return const Color(0xFFD97706);
      case 'PLATINUM':
        return const Color(0xFF6D28D9);
      default:
        return MaatramColors.secondaryText;
    }
  }

  Color _tierBg(String tier) {
    switch (tier.toUpperCase()) {
      case 'STARTER':
        return const Color(0xFFE0F2FE);
      case 'BRONZE':
        return const Color(0xFFFEF3C7);
      case 'SILVER':
        return const Color(0xFFF1F5F9);
      case 'GOLD':
        return const Color(0xFFFEF9C3);
      case 'PLATINUM':
        return const Color(0xFFF3E8FF);
      default:
        return const Color(0xFFF3F4F6);
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.listen<int>(yearFilterProvider, (prev, next) {
      if (prev != next && _selectedYear != next) {
        setState(() => _selectedYear = next);
        _loadAchievements();
      }
    });
    ref.listen<int>(achievementsRefreshProvider, (prev, next) {
      if (prev != next) {
        _loadAchievements();
      }
    });
    if (_isLoading) {
      return Padding(
        padding: const EdgeInsets.all(MaatramSpacing.md),
        child: Column(
          children: const [
            MaatramSkeletonBox(
              width: double.infinity,
              height: 84,
              borderRadius: BorderRadius.all(Radius.circular(24)),
            ),
            SizedBox(height: 16),
            Row(
              children: [
                Expanded(
                  child: MaatramSkeletonBox(
                    width: double.infinity,
                    height: 185,
                    borderRadius: BorderRadius.all(Radius.circular(24)),
                  ),
                ),
                SizedBox(width: 12),
                Expanded(
                  child: MaatramSkeletonBox(
                    width: double.infinity,
                    height: 185,
                    borderRadius: BorderRadius.all(Radius.circular(24)),
                  ),
                ),
              ],
            ),
          ],
        ),
      );
    }

    if (_errorMessage != null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(MaatramSpacing.lg),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.error_outline_rounded,
                  size: 44, color: MaatramColors.secondaryText),
              const SizedBox(height: 12),
              Text(
                _errorMessage!,
                style: MaatramTypography.bodyMedium
                    .copyWith(color: MaatramColors.deepNavy),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 12),
              ElevatedButton(
                onPressed: _loadAchievements,
                style: ElevatedButton.styleFrom(
                  backgroundColor: MaatramColors.primaryGold,
                  foregroundColor: MaatramColors.deepNavy,
                ),
                child: const Text('Retry'),
              ),
            ],
          ),
        ),
      );
    }

    final model = _achievements;
    if (model == null || model.items.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(MaatramSpacing.lg),
          child: Text(
            'No badges available yet.',
            style: MaatramTypography.bodyMedium
                .copyWith(color: MaatramColors.secondaryText),
          ),
        ),
      );
    }

    final categoryOrder = model.categories.isNotEmpty
        ? model.categories
        : _defaultCategoryOrder;
    final grouped = <String, List<AchievementModel>>{};
    for (final badge in model.items) {
      grouped.putIfAbsent(badge.category, () => []).add(badge);
    }
    final orderedCategories = [
      ...categoryOrder.where((c) => grouped.containsKey(c)),
      ...grouped.keys.where((c) => !categoryOrder.contains(c)),
    ];

    final currentYear = DateTime.now().year;
    final years = <int?>[null, currentYear, currentYear - 1, currentYear - 2];

    return RefreshIndicator(
      color: MaatramColors.primaryGold,
      onRefresh: _loadAchievements,
      child: ListView(
        padding: const EdgeInsets.all(MaatramSpacing.md),
        children: [
          // Summary Banner + Year Filter
          Container(
            padding: const EdgeInsets.all(MaatramSpacing.md),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: MaatramRadii.cardRadius,
              border: Border.all(color: MaatramColors.warmBorder),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Image.asset(
                      'assets/badges/01_first_spark_starter.png',
                      width: 48,
                      height: 48,
                      fit: BoxFit.contain,
                    ),
                    const SizedBox(width: 14),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${model.totalEarned} of ${model.totalAvailable} Badges Unlocked',
                            style: MaatramTypography.titleMedium.copyWith(
                              fontWeight: FontWeight.bold,
                              color: MaatramColors.deepNavy,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Lifetime milestones stay unlocked across all years',
                            style: MaatramTypography.bodySmall.copyWith(
                              color: MaatramColors.secondaryText,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: years.map((yr) {
                      final selected = _selectedYear == yr;
                      return Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: ChoiceChip(
                          label: Text(yr == null ? 'All Time' : yr.toString()),
                          selected: selected,
                          selectedColor: MaatramColors.primaryGold,
                          backgroundColor: const Color(0xFFFAF8F5),
                          labelStyle: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: selected
                                ? MaatramColors.deepNavy
                                : MaatramColors.secondaryText,
                          ),
                          side: BorderSide(
                            color: selected
                                ? MaatramColors.primaryGold
                                : MaatramColors.warmBorder,
                          ),
                          onSelected: (_) {
                            setState(() => _selectedYear = yr);
                            _loadAchievements();
                          },
                        ),
                      );
                    }).toList(),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: MaatramSpacing.md),

          // Category-wise sections
          for (final categoryName in orderedCategories) ...[
            Padding(
              padding: const EdgeInsets.only(top: 8, bottom: 10),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Expanded(
                    child: Text(
                      categoryName,
                      style: MaatramTypography.titleMedium.copyWith(
                        fontFamily: 'Georgia',
                        fontWeight: FontWeight.bold,
                        color: MaatramColors.deepNavy,
                      ),
                    ),
                  ),
                  Text(
                    '${grouped[categoryName]!.where((b) => b.isEarned).length}/${grouped[categoryName]!.length}',
                    style: MaatramTypography.labelSmall.copyWith(
                      color: MaatramColors.secondaryText,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
              ),
            ),
            GridView.builder(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                crossAxisCount: 2,
                crossAxisSpacing: 12,
                mainAxisSpacing: 12,
                childAspectRatio: 0.72,
              ),
              itemCount: grouped[categoryName]!.length,
              itemBuilder: (context, index) {
                final badge = grouped[categoryName]![index];
                return _buildBadgeCard(context, badge);
              },
            ),
            const SizedBox(height: MaatramSpacing.md),
          ],
          const SizedBox(height: MaatramSpacing.lg),
        ],
      ),
    );
  }

  Widget _buildBadgeCard(BuildContext context, AchievementModel badge) {
    final isEarned = badge.isEarned;
    final tierFg = _tierColor(badge.tier);
    final tierBg = _tierBg(badge.tier);

    return InkWell(
      onTap: () => showModalBottomSheet(
        context: context,
        isScrollControlled: true,
        backgroundColor: Colors.transparent,
        builder: (_) => AchievementDetailsModal(achievement: badge),
      ),
      borderRadius: BorderRadius.circular(24),
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: MaatramRadii.cardRadius,
          border: Border.all(
            color: isEarned
                ? MaatramColors.primaryGold
                : MaatramColors.warmBorder,
            width: isEarned ? 1.5 : 1.0,
          ),
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            // Top pills: Tier + Scope
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                  decoration: BoxDecoration(
                    color: tierBg,
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: Text(
                    badge.formattedTierLabel,
                    style: TextStyle(
                      fontSize: 9.5,
                      fontWeight: FontWeight.bold,
                      color: tierFg,
                    ),
                  ),
                ),
                const SizedBox(width: 4),
                Flexible(
                  child: Text(
                    badge.formattedScopeLabel,
                    style: const TextStyle(
                      fontSize: 9.5,
                      color: MaatramColors.secondaryText,
                      fontWeight: FontWeight.w500,
                    ),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    textAlign: TextAlign.end,
                  ),
                ),
              ],
            ),

            // Original mentor 3D badge artwork
            BadgeArtworkWidget(badge: badge, size: 70),

            // Name & Progress / Earned Date
            Column(
              children: [
                Text(
                  badge.title,
                  style: MaatramTypography.titleSmall.copyWith(
                    fontWeight: FontWeight.bold,
                    color: MaatramColors.deepNavy,
                  ),
                  textAlign: TextAlign.center,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                const SizedBox(height: 6),
                if (isEarned)
                  Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: const Color(0xFFECFDF5),
                      borderRadius: BorderRadius.circular(999),
                    ),
                    child: Text(
                      badge.awardedAt != null
                          ? 'Earned ${badge.formattedAwardedDate}'
                          : 'Unlocked',
                      style: const TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.bold,
                        color: MaatramColors.success,
                      ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  )
                else ...[
                  ClipRRect(
                    borderRadius: BorderRadius.circular(999),
                    child: LinearProgressIndicator(
                      value: (badge.progressPercent / 100.0).clamp(0.0, 1.0),
                      minHeight: 5,
                      backgroundColor: const Color(0xFFF3F4F6),
                      valueColor: const AlwaysStoppedAnimation<Color>(
                        MaatramColors.primaryGold,
                      ),
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    badge.formattedProgressText,
                    style: const TextStyle(
                      fontSize: 10,
                      color: MaatramColors.secondaryText,
                      fontWeight: FontWeight.w500,
                    ),
                    textAlign: TextAlign.center,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }
}
