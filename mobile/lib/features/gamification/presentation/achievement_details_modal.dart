import 'package:flutter/material.dart';
import '../../../core/models/achievement_model.dart';
import '../../../core/theme/colors.dart';
import '../../../core/theme/spacing.dart';
import '../../../core/theme/typography.dart';
import '../../../core/widgets/buttons/maatram_button.dart';
import 'widgets/badge_artwork_widget.dart';

class AchievementDetailsModal extends StatelessWidget {
  final AchievementModel achievement;

  const AchievementDetailsModal({super.key, required this.achievement});

  @override
  Widget build(BuildContext context) {
    final isEarned = achievement.isEarned;

    return Container(
      decoration: const BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
      ),
      padding: const EdgeInsets.all(MaatramSpacing.lg),
      child: SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            // Drag handle
            Container(
              width: 40,
              height: 4,
              decoration: BoxDecoration(
                color: MaatramColors.warmBorder,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            const SizedBox(height: MaatramSpacing.md),

            // Original Mentor 3D Badge Artwork
            BadgeArtworkWidget(badge: achievement, size: 104),
            const SizedBox(height: MaatramSpacing.md),

            // Category & Tier & Scope pills
            Wrap(
              spacing: 8,
              runSpacing: 6,
              alignment: WrapAlignment.center,
              children: [
                _pill(achievement.category, const Color(0xFFF3F4F6),
                    MaatramColors.deepNavy),
                _pill(achievement.formattedTierLabel, const Color(0xFFFEF3C7),
                    const Color(0xFFB45309)),
                _pill(achievement.formattedScopeLabel, const Color(0xFFE0F2FE),
                    const Color(0xFF0369A1)),
              ],
            ),
            const SizedBox(height: MaatramSpacing.md),

            // Title
            Text(
              achievement.title,
              style: MaatramTypography.headlineSmall.copyWith(
                fontFamily: 'Georgia',
                fontWeight: FontWeight.bold,
                color: MaatramColors.deepNavy,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 6),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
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

            // Exact Criteria
            Text(
              achievement.description,
              style: MaatramTypography.bodyMedium.copyWith(
                color: MaatramColors.deepNavy,
                height: 1.4,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: MaatramSpacing.md),

            // Real Progress Bar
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
                        achievement.formattedProgressText,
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
                      value: (achievement.progressPercent / 100.0)
                          .clamp(0.0, 1.0),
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

            if (isEarned && achievement.awardedAt != null) ...[
              const SizedBox(height: 12),
              Text(
                'Awarded on ${achievement.formattedAwardedDate}'
                '${achievement.evaluationPeriod != null && achievement.evaluationPeriod != 'LIFETIME' ? ' (${achievement.evaluationPeriod})' : ''}',
                style: MaatramTypography.bodySmall.copyWith(
                  color: MaatramColors.secondaryText,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
            const SizedBox(height: MaatramSpacing.lg),

            MaatramButton(
              label: isEarned ? 'Share Achievement' : 'Got It',
              leadingIcon:
                  isEarned ? const Icon(Icons.share_rounded, size: 18) : null,
              onPressed: () {
                Navigator.of(context).pop();
                if (isEarned) {
                  ScaffoldMessenger.of(context).showSnackBar(
                    SnackBar(
                        content: Text(
                            'Sharing "${achievement.title}" achievement!')),
                  );
                }
              },
            ),
            const SizedBox(height: 8),
          ],
        ),
      ),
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
