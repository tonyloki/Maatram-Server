import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../../core/models/achievement_model.dart';
import '../../../core/theme/colors.dart';
import '../../../core/theme/radii.dart';
import '../../../core/theme/spacing.dart';
import '../../../core/theme/typography.dart';
import '../../../core/widgets/buttons/maatram_button.dart';
import '../../../core/widgets/feedback/skeleton_loader.dart';
import '../../../core/widgets/layout/organic_background.dart';
import '../data/gamification_repository.dart';
import 'widgets/badge_artwork_widget.dart';

/// Deep-link screen for `/achievements/:id`, opened from unlock notifications.
class AchievementDetailScreen extends ConsumerStatefulWidget {
  final String badgeId;

  const AchievementDetailScreen({super.key, required this.badgeId});

  @override
  ConsumerState<AchievementDetailScreen> createState() =>
      _AchievementDetailScreenState();
}

class _AchievementDetailScreenState
    extends ConsumerState<AchievementDetailScreen> {
  AchievementModel? _badge;
  bool _isLoading = true;
  String? _errorMessage;

  @override
  void initState() {
    super.initState();
    _loadDetail();
  }

  @override
  void didUpdateWidget(covariant AchievementDetailScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.badgeId != widget.badgeId) {
      _loadDetail();
    }
  }

  Future<void> _loadDetail() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });

    if (widget.badgeId.trim().isEmpty) {
      setState(() {
        _errorMessage = 'Badge not found.';
        _isLoading = false;
      });
      return;
    }

    try {
      final repo = ref.read(gamificationRepositoryProvider);
      final badge = await repo.getAchievementDetail(widget.badgeId);
      if (!mounted) return;
      if (badge == null) {
        setState(() {
          _errorMessage = 'Badge not found.';
          _isLoading = false;
        });
        return;
      }
      setState(() {
        _badge = badge;
        _isLoading = false;
      });
      if (badge.isEarned) {
        ref.read(achievementsRefreshProvider.notifier).state++;
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _errorMessage = 'Unable to load badge details right now.';
        _isLoading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return MaatramOrganicBackground(
      child: Scaffold(
        backgroundColor: Colors.transparent,
        appBar: AppBar(
          backgroundColor: Colors.transparent,
          elevation: 0,
          leading: IconButton(
            icon: const Icon(Icons.arrow_back_rounded,
                color: MaatramColors.deepNavy),
            onPressed: () {
              if (context.canPop()) {
                context.pop();
              } else {
                context.go('/achievements');
              }
            },
          ),
          title: Text(
            'Badge Details',
            style: MaatramTypography.headlineMedium.copyWith(
              fontFamily: 'Georgia',
              fontWeight: FontWeight.bold,
              color: MaatramColors.deepNavy,
            ),
          ),
        ),
        body: _buildBody(context),
      ),
    );
  }

  Widget _buildBody(BuildContext context) {
    if (_isLoading) {
      return const Padding(
        padding: EdgeInsets.all(MaatramSpacing.lg),
        child: Column(
          children: [
            MaatramSkeletonBox(
              width: double.infinity,
              height: 280,
              borderRadius: BorderRadius.all(Radius.circular(24)),
            ),
          ],
        ),
      );
    }

    if (_errorMessage != null || _badge == null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(MaatramSpacing.lg),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.error_outline_rounded,
                  size: 48, color: MaatramColors.secondaryText),
              const SizedBox(height: 12),
              Text(
                _errorMessage ?? 'Badge not found.',
                style: MaatramTypography.bodyMedium
                    .copyWith(color: MaatramColors.deepNavy),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 16),
              MaatramButton(
                label: 'Retry',
                onPressed: _loadDetail,
              ),
            ],
          ),
        ),
      );
    }

    final badge = _badge!;
    final isEarned = badge.isEarned;

    return ListView(
      padding: const EdgeInsets.all(MaatramSpacing.md),
      children: [
        Container(
          padding: const EdgeInsets.all(MaatramSpacing.lg),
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
            children: [
              BadgeArtworkWidget(badge: badge, size: 120),
              const SizedBox(height: MaatramSpacing.md),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                alignment: WrapAlignment.center,
                children: [
                  _pill(badge.category, const Color(0xFFF3F4F6),
                      MaatramColors.deepNavy),
                  _pill(badge.formattedTierLabel, const Color(0xFFFEF3C7),
                      const Color(0xFFB45309)),
                  _pill(badge.formattedScopeLabel, const Color(0xFFE0F2FE),
                      const Color(0xFF0369A1)),
                ],
              ),
              const SizedBox(height: MaatramSpacing.md),
              Text(
                badge.title,
                style: MaatramTypography.headlineSmall.copyWith(
                  fontFamily: 'Georgia',
                  fontWeight: FontWeight.bold,
                  color: MaatramColors.deepNavy,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 6),
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: isEarned
                      ? const Color(0xFFECFDF5)
                      : const Color(0xFFF3F4F6),
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  isEarned ? 'Unlocked' : 'Locked Milestone',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.bold,
                    color: isEarned
                        ? MaatramColors.success
                        : MaatramColors.secondaryText,
                  ),
                ),
              ),
              const SizedBox(height: MaatramSpacing.md),
              Text(
                badge.description,
                style: MaatramTypography.bodyMedium.copyWith(
                  color: MaatramColors.deepNavy,
                  height: 1.4,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: MaatramSpacing.md),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: const Color(0xFFFAF8F5),
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: MaatramColors.warmBorder),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text(
                          'Progress',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: MaatramColors.secondaryText,
                          ),
                        ),
                        Text(
                          badge.formattedProgressText,
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.bold,
                            color: MaatramColors.deepNavy,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(999),
                      child: LinearProgressIndicator(
                        value: (badge.progressPercent / 100.0).clamp(0.0, 1.0),
                        minHeight: 7,
                        backgroundColor: MaatramColors.warmBorder,
                        valueColor: AlwaysStoppedAnimation<Color>(
                          isEarned
                              ? MaatramColors.success
                              : MaatramColors.primaryGold,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              if (isEarned && badge.awardedAt != null) ...[
                const SizedBox(height: 12),
                Text(
                  'Awarded on ${badge.formattedAwardedDate}',
                  style: MaatramTypography.bodySmall.copyWith(
                    color: MaatramColors.secondaryText,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }

  Widget _pill(String label, Color bg, Color fg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w600,
          color: fg,
        ),
      ),
    );
  }
}
