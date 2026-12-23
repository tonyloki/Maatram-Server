import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router/route_names.dart';
import '../../../../core/auth/auth_controller.dart';
import '../../../../core/models/achievement_model.dart';
import '../../../../core/models/notification_model.dart';
import '../../../../core/theme/colors.dart';
import '../../../../core/theme/radii.dart';
import '../../../../core/theme/spacing.dart';
import '../../../../core/theme/typography.dart';
import '../../../home/state/home_controller.dart';
import '../../../more/data/more_repository.dart';
import '../../data/gamification_repository.dart';
import 'badge_artwork_widget.dart';

/// Listens for newly unlocked badge notifications and presents a LeetCode-style
/// celebration popup directly over the active screen.
class BadgeUnlockPopupListener extends ConsumerStatefulWidget {
  final Widget child;

  const BadgeUnlockPopupListener({super.key, required this.child});

  @override
  ConsumerState<BadgeUnlockPopupListener> createState() =>
      _BadgeUnlockPopupListenerState();
}

class _BadgeUnlockPopupListenerState
    extends ConsumerState<BadgeUnlockPopupListener> with WidgetsBindingObserver {
  final Set<String> _seenNotificationIds = <String>{};
  bool _isChecking = false;
  bool _isDialogOpen = false;
  Timer? _pollTimer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) => _checkForNewBadges());
    _pollTimer = Timer.periodic(
      const Duration(seconds: 20),
      (_) => _checkForNewBadges(),
    );
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _checkForNewBadges();
    }
  }

  String? _extractBadgeId(String? actionUrl) {
    if (actionUrl == null || actionUrl.isEmpty) return null;
    final match = RegExp(r'/achievements/([0-9a-fA-F-]{8,})').firstMatch(actionUrl);
    return match?.group(1);
  }

  Future<void> _checkForNewBadges() async {
    if (!mounted || _isChecking || _isDialogOpen) return;
    final auth = ref.read(authControllerProvider);
    if (!auth.isAuthenticated) return;

    _isChecking = true;
    try {
      final list = await ref
          .read(moreRepositoryProvider)
          .getNotifications(unreadOnly: true, page: 1, limit: 15);
      if (!mounted || list == null) return;

      final badgeNotifs = list.items.where((n) {
        final isBadge = n.type == 'ACHIEVEMENT_UNLOCKED' ||
            (n.actionUrl?.startsWith('/achievements/') ?? false);
        return !n.isRead && isBadge && !_seenNotificationIds.contains(n.id);
      }).toList();

      if (badgeNotifs.isEmpty) return;

      await _showNextPopup(badgeNotifs, 0);
    } finally {
      _isChecking = false;
    }
  }

  Future<void> _showNextPopup(
      List<NotificationModel> notifs, int index) async {
    if (!mounted || index >= notifs.length) return;
    final notif = notifs[index];
    _seenNotificationIds.add(notif.id);
    final badgeId = _extractBadgeId(notif.actionUrl);
    if (badgeId == null) {
      await _showNextPopup(notifs, index + 1);
      return;
    }

    AchievementModel? badge;
    try {
      badge = await ref
          .read(gamificationRepositoryProvider)
          .getAchievementDetail(badgeId);
    } catch (_) {
      badge = null;
    }
    if (!mounted) return;

    _isDialogOpen = true;
    final action = await showDialog<String>(
      context: context,
      barrierDismissible: true,
      builder: (ctx) => _BadgeUnlockDialog(
        notification: notif,
        badge: badge,
        remainingCount: notifs.length - index - 1,
      ),
    );
    _isDialogOpen = false;

    await ref.read(moreRepositoryProvider).markNotificationAsRead(notif.id);
    ref.read(achievementsRefreshProvider.notifier).state++;
    ref.read(homeControllerProvider.notifier).refresh();

    if (!mounted) return;
    if (action == 'view') {
      context.push('${RouteNames.achievementsPath}/$badgeId');
      return;
    }
    if (index + 1 < notifs.length) {
      await _showNextPopup(notifs, index + 1);
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.listen<int>(
      homeControllerProvider.select((s) => s.unreadNotifications),
      (prev, next) {
        if (next > (prev ?? 0)) {
          _checkForNewBadges();
        }
      },
    );
    return widget.child;
  }
}

class _BadgeUnlockDialog extends StatelessWidget {
  final NotificationModel notification;
  final AchievementModel? badge;
  final int remainingCount;

  const _BadgeUnlockDialog({
    required this.notification,
    required this.badge,
    required this.remainingCount,
  });

  @override
  Widget build(BuildContext context) {
    final title = badge?.title ??
        notification.title.replaceFirst(RegExp(r'^Badge Unlocked:\s*'), '');
    final tier = badge?.tier ?? 'Achievement';
    final description = badge?.description ?? notification.message;

    return Dialog(
      backgroundColor: const Color(0xFFFAF8F5),
      shape: RoundedRectangleBorder(
        borderRadius: MaatramRadii.cardRadius,
        side: const BorderSide(color: MaatramColors.primaryGold, width: 2),
      ),
      child: Padding(
        padding: const EdgeInsets.all(MaatramSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
              decoration: BoxDecoration(
                color: const Color(0xFFFEF3C7),
                borderRadius: BorderRadius.circular(999),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.auto_awesome_rounded,
                      size: 16, color: Color(0xFFD97706)),
                  const SizedBox(width: 6),
                  Text(
                    remainingCount > 0
                        ? 'BADGE UNLOCKED! (+$remainingCount more)'
                        : 'BADGE UNLOCKED!',
                    style: MaatramTypography.labelSmall.copyWith(
                      color: const Color(0xFF92400E),
                      fontWeight: FontWeight.w800,
                      letterSpacing: 0.6,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: MaatramSpacing.md),
            if (badge != null)
              Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(24),
                  border: Border.all(color: MaatramColors.warmBorder),
                  boxShadow: [
                    BoxShadow(
                      color: MaatramColors.primaryGold.withValues(alpha: 0.22),
                      blurRadius: 20,
                      spreadRadius: 2,
                    ),
                  ],
                ),
                child: BadgeArtworkWidget(badge: badge!, size: 112),
              )
            else
              const Icon(Icons.emoji_events_rounded,
                  size: 72, color: MaatramColors.primaryGold),
            const SizedBox(height: MaatramSpacing.md),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: BorderRadius.circular(999),
                border: Border.all(color: MaatramColors.warmBorder),
              ),
              child: Text(
                tier,
                style: MaatramTypography.labelSmall.copyWith(
                  color: MaatramColors.deepNavy,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ),
            const SizedBox(height: 8),
            Text(
              title,
              style: MaatramTypography.headlineSmall.copyWith(
                fontFamily: 'Georgia',
                fontWeight: FontWeight.bold,
                color: MaatramColors.deepNavy,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 6),
            Text(
              description,
              style: MaatramTypography.bodySmall.copyWith(
                color: MaatramColors.secondaryText,
                height: 1.4,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: MaatramSpacing.lg),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: () => Navigator.of(context).pop('dismiss'),
                    style: OutlinedButton.styleFrom(
                      backgroundColor: Colors.white,
                      side: const BorderSide(color: MaatramColors.warmBorder),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14),
                      ),
                      padding: const EdgeInsets.symmetric(vertical: 12),
                    ),
                    child: Text(
                      remainingCount > 0 ? 'Next Badge' : 'Awesome!',
                      style: MaatramTypography.labelLarge.copyWith(
                        color: MaatramColors.deepNavy,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: ElevatedButton(
                    onPressed: () => Navigator.of(context).pop('view'),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: MaatramColors.primaryGold,
                      foregroundColor: MaatramColors.deepNavy,
                      elevation: 0,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14),
                      ),
                      padding: const EdgeInsets.symmetric(vertical: 12),
                    ),
                    child: Text(
                      'View Badge',
                      style: MaatramTypography.labelLarge.copyWith(
                        color: MaatramColors.deepNavy,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
