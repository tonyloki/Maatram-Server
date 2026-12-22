import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../../core/auth/auth_controller.dart';
import '../../../core/models/notification_model.dart';
import '../../../core/theme/colors.dart';
import '../../../core/theme/radii.dart';
import '../../../core/theme/spacing.dart';
import '../../../core/theme/typography.dart';
import '../../../core/widgets/buttons/maatram_button.dart';
import '../../../core/widgets/layout/organic_background.dart';

class NotificationDetailsScreen extends ConsumerStatefulWidget {
  final String notificationId;
  final NotificationModel? notification;

  const NotificationDetailsScreen({
    super.key,
    required this.notificationId,
    this.notification,
  });

  @override
  ConsumerState<NotificationDetailsScreen> createState() =>
      _NotificationDetailsScreenState();
}

class _NotificationDetailsScreenState
    extends ConsumerState<NotificationDetailsScreen> {
  NotificationModel? _notification;
  bool _isLoading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _notification = widget.notification;
    if (_notification == null) {
      _fetchNotification();
    }
  }

  Future<void> _fetchNotification() async {
    setState(() {
      _isLoading = true;
      _error = null;
    });
    try {
      final apiClient = ref.read(apiClientProvider);
      final res =
          await apiClient.get('/notifications/${widget.notificationId}');
      if (res.data is Map<String, dynamic>) {
        setState(() {
          _notification =
              NotificationModel.fromJson(res.data as Map<String, dynamic>);
          _isLoading = false;
        });
      } else {
        setState(() {
          _error = 'Notification could not be loaded.';
          _isLoading = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _error = 'Unable to load notification details.';
          _isLoading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final n = _notification;
    final actionUrl = n?.actionUrl;
    final isBadgeNotification = (n?.type == 'ACHIEVEMENT_UNLOCKED') ||
        (actionUrl != null && actionUrl.startsWith('/achievements/'));

    return MaatramOrganicBackground(
      child: Scaffold(
        backgroundColor: Colors.transparent,
        appBar: AppBar(
          backgroundColor: Colors.transparent,
          elevation: 0,
          leading: IconButton(
            icon: const Icon(Icons.arrow_back_rounded,
                color: MaatramColors.deepNavy),
            onPressed: () => context.pop(),
          ),
          title: Text(
            'Notification',
            style: MaatramTypography.headlineMedium.copyWith(
              fontFamily: 'Georgia',
              fontWeight: FontWeight.bold,
              color: MaatramColors.deepNavy,
            ),
          ),
        ),
        body: _isLoading
            ? const Center(
                child: CircularProgressIndicator(
                    color: MaatramColors.primaryGold),
              )
            : _error != null && n == null
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(MaatramSpacing.lg),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(
                            _error!,
                            style: MaatramTypography.bodyMedium.copyWith(
                              color: MaatramColors.deepNavy,
                            ),
                            textAlign: TextAlign.center,
                          ),
                          const SizedBox(height: 16),
                          MaatramButton(
                            label: 'Retry',
                            onPressed: _fetchNotification,
                          ),
                        ],
                      ),
                    ),
                  )
                : ListView(
                    padding: const EdgeInsets.all(MaatramSpacing.md),
                    children: [
                      Container(
                        padding: const EdgeInsets.all(MaatramSpacing.lg),
                        decoration: BoxDecoration(
                          color: Colors.white,
                          borderRadius: MaatramRadii.cardRadius,
                          border: Border.all(color: MaatramColors.warmBorder),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 10, vertical: 4),
                                  decoration: BoxDecoration(
                                    color: MaatramColors.primaryGold
                                        .withValues(alpha: 0.2),
                                    borderRadius: BorderRadius.circular(999),
                                  ),
                                  child: Text(
                                    n?.type ?? 'ALERT',
                                    style: const TextStyle(
                                      fontSize: 11,
                                      fontWeight: FontWeight.bold,
                                      color: MaatramColors.deepNavy,
                                    ),
                                  ),
                                ),
                                Flexible(
                                  child: Text(
                                    n?.fullDate ?? '—',
                                    style: MaatramTypography.bodySmall.copyWith(
                                        color: MaatramColors.secondaryText),
                                    textAlign: TextAlign.end,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 16),
                            Text(
                              n?.title ?? 'Notification Update',
                              style: MaatramTypography.titleLarge.copyWith(
                                fontFamily: 'Georgia',
                                fontWeight: FontWeight.bold,
                                color: MaatramColors.deepNavy,
                              ),
                            ),
                            const SizedBox(height: 12),
                            const Divider(color: MaatramColors.warmBorder),
                            const SizedBox(height: 12),
                            Text(
                              n?.message ??
                                  'Thank you for being an active part of the Maatram volunteer movement. Stay tuned for further updates.',
                              style: MaatramTypography.bodyMedium.copyWith(
                                color: MaatramColors.deepNavy,
                                height: 1.5,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: MaatramSpacing.xl),
                      if (actionUrl != null && actionUrl.isNotEmpty) ...[
                        MaatramButton(
                          label: isBadgeNotification
                              ? 'View Badge'
                              : 'View Related Event',
                          onPressed: () {
                            context.push(actionUrl);
                          },
                        ),
                        const SizedBox(height: 12),
                      ],
                      OutlinedButton(
                        onPressed: () => context.pop(),
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size.fromHeight(48),
                          side: const BorderSide(
                              color: MaatramColors.warmBorder),
                          shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(16)),
                        ),
                        child: Text(
                          'Back to Notifications',
                          style: MaatramTypography.labelLarge
                              .copyWith(color: MaatramColors.deepNavy),
                        ),
                      ),
                    ],
                  ),
      ),
    );
  }
}
