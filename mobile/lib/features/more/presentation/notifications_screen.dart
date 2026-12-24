import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../../app/router/route_names.dart';
import '../../../core/models/notification_model.dart';
import '../../../core/theme/colors.dart';
import '../../../core/theme/radii.dart';
import '../../../core/theme/spacing.dart';
import '../../../core/theme/typography.dart';
import '../../../core/widgets/feedback/empty_state.dart';
import '../../../core/widgets/feedback/skeleton_loader.dart';
import '../../../core/widgets/layout/organic_background.dart';
import '../data/more_repository.dart';

class NotificationsScreen extends ConsumerStatefulWidget {
  const NotificationsScreen({super.key});

  @override
  ConsumerState<NotificationsScreen> createState() =>
      _NotificationsScreenState();
}

class _NotificationsScreenState extends ConsumerState<NotificationsScreen> {
  static const int _pageSize = 20;

  List<NotificationModel> _items = [];
  int _total = 0;
  int _unreadCount = 0;
  int _currentPage = 1;
  int _totalPages = 1;
  bool _isLoading = true;
  bool _isLoadingMore = false;
  String? _errorMessage;
  String? _loadMoreError;
  int _requestSeq = 0;

  bool get _hasMore => _currentPage < _totalPages;

  @override
  void initState() {
    super.initState();
    _loadNotifications();
  }

  Future<void> _loadNotifications() async {
    final seq = ++_requestSeq;
    setState(() {
      _isLoading = true;
      _errorMessage = null;
      _loadMoreError = null;
    });

    try {
      final repo = ref.read(moreRepositoryProvider);
      final data = await repo.getNotifications(page: 1, limit: _pageSize);
      if (!mounted || seq != _requestSeq) return;

      final items = data?.items ?? [];
      setState(() {
        _items = items;
        _total = data?.total ?? items.length;
        _unreadCount = data?.unreadCount ?? 0;
        _currentPage = data?.page ?? 1;
        _totalPages = data?.totalPages ?? 1;
        _isLoading = false;
      });
    } catch (e) {
      if (!mounted || seq != _requestSeq) return;
      setState(() {
        _errorMessage = e.toString();
        _isLoading = false;
      });
    }
  }

  Future<void> _loadMore() async {
    if (_isLoading || _isLoadingMore || !_hasMore) return;
    final seq = _requestSeq;
    final nextPage = _currentPage + 1;

    setState(() {
      _isLoadingMore = true;
      _loadMoreError = null;
    });

    try {
      final repo = ref.read(moreRepositoryProvider);
      final data = await repo.getNotifications(page: nextPage, limit: _pageSize);
      if (!mounted || seq != _requestSeq) return;

      final seenIds = _items.map((n) => n.id).toSet();
      final merged = [..._items];
      for (final item in data?.items ?? <NotificationModel>[]) {
        if (seenIds.add(item.id)) {
          merged.add(item);
        }
      }

      setState(() {
        _items = merged;
        _total = data?.total ?? merged.length;
        _unreadCount = data?.unreadCount ?? _unreadCount;
        _currentPage = data?.page ?? nextPage;
        _totalPages = data?.totalPages ?? _totalPages;
        _isLoadingMore = false;
      });
    } catch (e) {
      if (!mounted || seq != _requestSeq) return;
      setState(() {
        _loadMoreError = e.toString();
        _isLoadingMore = false;
      });
    }
  }

  Future<void> _markAllAsRead() async {
    final repo = ref.read(moreRepositoryProvider);
    final ok = await repo.markAllNotificationsAsRead();
    if (ok && mounted) {
      await _loadNotifications();
    }
  }

  Future<void> _openNotification(NotificationModel item) async {
    if (!item.isRead) {
      setState(() {
        _items = _items
            .map((n) => n.id == item.id
                ? NotificationModel(
                    id: n.id,
                    userId: n.userId,
                    title: n.title,
                    message: n.message,
                    type: n.type,
                    actionUrl: n.actionUrl,
                    isRead: true,
                    readAt: DateTime.now(),
                    createdAt: n.createdAt,
                  )
                : n)
            .toList();
        if (_unreadCount > 0) _unreadCount -= 1;
      });
      ref.read(moreRepositoryProvider).markNotificationAsRead(item.id);
    }
    if (!mounted) return;
    context.push(
      RouteNames.notificationDetailsPath.replaceAll(':id', item.id),
      extra: item,
    );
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
            tooltip: 'Back',
            icon: const Icon(Icons.arrow_back_rounded,
                color: MaatramColors.deepNavy),
            onPressed: () => context.pop(),
          ),
          title: Text(
            'Notifications',
            style: MaatramTypography.headlineMedium.copyWith(
              fontFamily: 'Georgia',
              fontWeight: FontWeight.bold,
              color: MaatramColors.deepNavy,
            ),
          ),
          actions: [
            if (_unreadCount > 0)
              TextButton(
                onPressed: _markAllAsRead,
                child: Text(
                  'Mark all read',
                  style: MaatramTypography.labelSmall.copyWith(
                    fontWeight: FontWeight.bold,
                    color: MaatramColors.deepNavy,
                  ),
                ),
              ),
          ],
        ),
        body: _isLoading
            ? const Padding(
                padding: EdgeInsets.all(MaatramSpacing.md),
                child: Column(
                  children: [
                    MaatramSkeletonBox(
                        width: double.infinity,
                        height: 72,
                        borderRadius: BorderRadius.all(Radius.circular(16))),
                    SizedBox(height: 10),
                    MaatramSkeletonBox(
                        width: double.infinity,
                        height: 72,
                        borderRadius: BorderRadius.all(Radius.circular(16))),
                    SizedBox(height: 10),
                    MaatramSkeletonBox(
                        width: double.infinity,
                        height: 72,
                        borderRadius: BorderRadius.all(Radius.circular(16))),
                  ],
                ),
              )
            : _errorMessage != null && _items.isEmpty
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(MaatramSpacing.lg),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.cloud_off_rounded,
                              size: 44, color: MaatramColors.error),
                          const SizedBox(height: 12),
                          Text(
                            'Unable to load notifications',
                            style: MaatramTypography.titleMedium.copyWith(
                              color: MaatramColors.deepNavy,
                              fontWeight: FontWeight.bold,
                            ),
                          ),
                          const SizedBox(height: 6),
                          Text(
                            _errorMessage!,
                            textAlign: TextAlign.center,
                            style: MaatramTypography.bodySmall.copyWith(
                              color: MaatramColors.secondaryTextAccessible,
                            ),
                          ),
                          const SizedBox(height: 16),
                          ElevatedButton.icon(
                            onPressed: _loadNotifications,
                            icon: const Icon(Icons.refresh_rounded, size: 18),
                            label: const Text('Retry'),
                            style: ElevatedButton.styleFrom(
                              backgroundColor: MaatramColors.primaryGold,
                              foregroundColor: MaatramColors.deepNavy,
                            ),
                          ),
                        ],
                      ),
                    ),
                  )
                : _items.isEmpty
                    ? RefreshIndicator(
                        color: MaatramColors.primaryGold,
                        onRefresh: _loadNotifications,
                        child: ListView(
                          physics: const AlwaysScrollableScrollPhysics(),
                          children: const [
                            SizedBox(height: 100),
                            MaatramEmptyState(
                              title: 'All Caught Up!',
                              description:
                                  'You have no new notifications right now. Check back later for updates.',
                              icon: Icons.notifications_none_rounded,
                            ),
                          ],
                        ),
                      )
                    : RefreshIndicator(
                        color: MaatramColors.primaryGold,
                        onRefresh: _loadNotifications,
                        child: ListView.separated(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: const EdgeInsets.all(MaatramSpacing.md),
                          itemCount: _items.length + 1,
                          separatorBuilder: (_, __) =>
                              const SizedBox(height: 10),
                          itemBuilder: (context, index) {
                            if (index == _items.length) {
                              return _buildPaginationFooter();
                            }
                            final item = _items[index];
                            return Semantics(
                              button: true,
                              label:
                                  '${item.isRead ? '' : 'Unread notification: '}${item.title}. ${item.message}. ${item.formattedTimeAgo}',
                              child: InkWell(
                                onTap: () => _openNotification(item),
                                borderRadius: BorderRadius.circular(20),
                                child: Container(
                                  padding:
                                      const EdgeInsets.all(MaatramSpacing.md),
                                  decoration: BoxDecoration(
                                    color: Colors.white,
                                    borderRadius: MaatramRadii.cardRadius,
                                    border: Border.all(
                              color: item.isRead
                                  ? MaatramColors.warmBorder
                                  : MaatramColors.primaryGold
                                      .withValues(alpha: 0.5),
                              width: item.isRead ? 1.0 : 1.5,
                            ),
                          ),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Container(
                                width: 40,
                                height: 40,
                                decoration: BoxDecoration(
                                  color: item.isRead
                                      ? const Color(0xFFF3F4F6)
                                      : MaatramColors.primaryGold
                                          .withValues(alpha: 0.2),
                                  shape: BoxShape.circle,
                                ),
                                child: Icon(
                                  _getIconForType(item.type),
                                  color: item.isRead
                                      ? MaatramColors.secondaryText
                                      : MaatramColors.deepNavy,
                                  size: 20,
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      mainAxisAlignment:
                                          MainAxisAlignment.spaceBetween,
                                      children: [
                                        Expanded(
                                          child: Text(
                                            item.title,
                                            style: MaatramTypography.titleSmall
                                                .copyWith(
                                              fontWeight: item.isRead
                                                  ? FontWeight.w600
                                                  : FontWeight.bold,
                                              color: MaatramColors.deepNavy,
                                            ),
                                          ),
                                        ),
                                        if (!item.isRead)
                                          Container(
                                            width: 8,
                                            height: 8,
                                            decoration: const BoxDecoration(
                                              color: MaatramColors.primaryGold,
                                              shape: BoxShape.circle,
                                            ),
                                          ),
                                      ],
                                    ),
                                    const SizedBox(height: 4),
                                    Text(
                                      item.message,
                                      style:
                                          MaatramTypography.bodySmall.copyWith(
                                        color: MaatramColors.secondaryText,
                                      ),
                                      maxLines: 2,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                    const SizedBox(height: 6),
                                    Text(
                                      item.formattedTimeAgo,
                                      style: TextStyle(
                                        fontSize: 11,
                                        color: MaatramColors.secondaryText
                                            .withValues(alpha: 0.8),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                          ),
                        ),
                              ),
                            );
                          },
                        ),
                      ),
      ),
    );
  }

  Widget _buildPaginationFooter() {
    if (_isLoadingMore) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 12),
        child: Center(
          child: SizedBox(
            width: 24,
            height: 24,
            child: CircularProgressIndicator(
              strokeWidth: 2.5,
              color: MaatramColors.primaryGold,
            ),
          ),
        ),
      );
    }

    if (_loadMoreError != null) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(
          children: [
            Text(
              'Failed to load more notifications.',
              style: MaatramTypography.bodySmall.copyWith(
                color: MaatramColors.errorDark,
              ),
            ),
            const SizedBox(height: 6),
            TextButton.icon(
              onPressed: _loadMore,
              icon: const Icon(Icons.refresh_rounded, size: 16),
              label: const Text('Retry'),
            ),
          ],
        ),
      );
    }

    if (_hasMore) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Center(
          child: OutlinedButton(
            onPressed: _loadMore,
            style: OutlinedButton.styleFrom(
              foregroundColor: MaatramColors.deepNavy,
              side: const BorderSide(color: MaatramColors.warmBorder),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(16),
              ),
            ),
            child: Text('Load More (${_items.length} of $_total)'),
          ),
        ),
      );
    }

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10),
      child: Center(
        child: Text(
          'Showing all $_total notifications',
          style: MaatramTypography.bodySmall.copyWith(
            color: MaatramColors.secondaryTextAccessible,
          ),
        ),
      ),
    );
  }

  IconData _getIconForType(String type) {
    switch (type.toUpperCase()) {
      case 'EVENT_REGISTRATION':
      case 'EVENT_SELECTION':
        return Icons.event_available_rounded;
      case 'GAMIFICATION_POINTS':
      case 'ACHIEVEMENT':
        return Icons.stars_rounded;
      case 'BROADCAST':
        return Icons.campaign_rounded;
      default:
        return Icons.notifications_active_rounded;
    }
  }
}
