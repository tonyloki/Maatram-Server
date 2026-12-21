import 'package:flutter/material.dart';
import '../../../../core/models/achievement_model.dart';
import '../../../../core/theme/colors.dart';

/// Renders the original mentor-provided 3D badge PNG artwork with
/// distinct visual treatments for Earned, In-Progress, and Locked states.
class BadgeArtworkWidget extends StatelessWidget {
  final AchievementModel badge;
  final double size;

  const BadgeArtworkWidget({
    super.key,
    required this.badge,
    this.size = 76,
  });

  // Standard luminance grayscale matrix for locked/in-progress states
  static const List<double> _grayscaleMatrix = <double>[
    0.2126, 0.7152, 0.0722, 0, 0,
    0.2126, 0.7152, 0.0722, 0, 0,
    0.2126, 0.7152, 0.0722, 0, 0,
    0,      0,      0,      1, 0,
  ];

  @override
  Widget build(BuildContext context) {
    final isEarned = badge.isEarned;
    final isInProgress = badge.isInProgress;
    final progressValue = (badge.progressPercent / 100.0).clamp(0.0, 1.0);

    final artwork = Image.asset(
      badge.localAssetPath,
      width: size,
      height: size,
      fit: BoxFit.contain,
      errorBuilder: (_, __, ___) => SizedBox(
        width: size,
        height: size,
        child: const Icon(
          Icons.military_tech_rounded,
          color: MaatramColors.secondaryText,
        ),
      ),
    );

    Widget renderedArtwork;
    if (isEarned) {
      renderedArtwork = Container(
        width: size + 10,
        height: size + 10,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          boxShadow: [
            BoxShadow(
              color: MaatramColors.primaryGold.withValues(alpha: 0.25),
              blurRadius: 12,
              spreadRadius: 1,
            ),
          ],
        ),
        child: Center(child: artwork),
      );
    } else if (isInProgress) {
      renderedArtwork = SizedBox(
        width: size + 10,
        height: size + 10,
        child: Stack(
          alignment: Alignment.center,
          children: [
            SizedBox(
              width: size + 8,
              height: size + 8,
              child: CircularProgressIndicator(
                value: progressValue,
                strokeWidth: 3.0,
                backgroundColor: MaatramColors.warmBorder,
                valueColor: const AlwaysStoppedAnimation<Color>(
                  MaatramColors.primaryGold,
                ),
              ),
            ),
            Opacity(
              opacity: 0.78,
              child: ColorFiltered(
                colorFilter: const ColorFilter.matrix(_grayscaleMatrix),
                child: artwork,
              ),
            ),
          ],
        ),
      );
    } else {
      renderedArtwork = SizedBox(
        width: size + 10,
        height: size + 10,
        child: Stack(
          alignment: Alignment.center,
          children: [
            Opacity(
              opacity: 0.45,
              child: ColorFiltered(
                colorFilter: const ColorFilter.matrix(_grayscaleMatrix),
                child: artwork,
              ),
            ),
            Positioned(
              right: 2,
              bottom: 2,
              child: Container(
                padding: const EdgeInsets.all(4),
                decoration: BoxDecoration(
                  color: Colors.white,
                  shape: BoxShape.circle,
                  border: Border.all(color: MaatramColors.warmBorder),
                ),
                child: const Icon(
                  Icons.lock_rounded,
                  size: 12,
                  color: MaatramColors.secondaryText,
                ),
              ),
            ),
          ],
        ),
      );
    }

    return renderedArtwork;
  }
}
