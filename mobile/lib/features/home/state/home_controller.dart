import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../core/auth/auth_controller.dart';
import '../../../core/models/event_model.dart';
import '../../../core/models/event_registration_model.dart';
import '../../../core/models/gamification_summary_model.dart';
import '../../../core/models/volunteer_profile_model.dart';
import '../../../core/state/year_filter_provider.dart';
import '../data/home_repository.dart';

/// Provider for the HomeRepository
final homeRepositoryProvider = Provider<HomeRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return HomeRepository(apiClient: apiClient);
});

/// Immutable state container supporting independent section loading and error isolation
class HomeState {
  final AsyncValue<VolunteerProfileModel> profile;
  final AsyncValue<GamificationSummaryModel> gamification;
  final AsyncValue<List<EventModel>> events;
  final Map<String, EventRegistrationModel> registrations;
  final String? registrationsError;
  final int unreadNotifications;
  final bool isRefreshing;

  const HomeState({
    required this.profile,
    required this.gamification,
    required this.events,
    this.registrations = const {},
    this.registrationsError,
    this.unreadNotifications = 0,
    this.isRefreshing = false,
  });

  bool get isLoadingInitial =>
      profile.isLoading && gamification.isLoading && events.isLoading;

  HomeState copyWith({
    AsyncValue<VolunteerProfileModel>? profile,
    AsyncValue<GamificationSummaryModel>? gamification,
    AsyncValue<List<EventModel>>? events,
    Map<String, EventRegistrationModel>? registrations,
    String? registrationsError,
    bool clearRegistrationsError = false,
    int? unreadNotifications,
    bool? isRefreshing,
  }) {
    return HomeState(
      profile: profile ?? this.profile,
      gamification: gamification ?? this.gamification,
      events: events ?? this.events,
      registrations: registrations ?? this.registrations,
      registrationsError: clearRegistrationsError
          ? null
          : (registrationsError ?? this.registrationsError),
      unreadNotifications: unreadNotifications ?? this.unreadNotifications,
      isRefreshing: isRefreshing ?? this.isRefreshing,
    );
  }
}

/// Controller orchestrating parallel and resilient data fetches for the volunteer Home Screen
class HomeController extends StateNotifier<HomeState> {
  final HomeRepository _repository;
  final int? _cycleYear;
  int _loadSeq = 0;

  HomeController({
    required HomeRepository repository,
    int? cycleYear,
    bool loadOnInit = true,
  })  : _repository = repository,
        _cycleYear = cycleYear,
        super(const HomeState(
          profile: AsyncValue.loading(),
          gamification: AsyncValue.loading(),
          events: AsyncValue.loading(),
        )) {
    if (loadOnInit) {
      loadAll();
    }
  }

  /// Initial load or full reload with concurrent requests and graceful individual fallbacks
  Future<void> loadAll() async {
    final seq = ++_loadSeq;
    // 1. Kick off all fetch operations concurrently
    final profileFuture = _fetchProfile(seq);
    final gamificationFuture = _fetchGamification(seq);
    final eventsFuture = _fetchEvents(seq);
    final notificationsFuture = _fetchNotifications(seq);
    final registrationsFuture = _fetchRegistrations(seq);

    await Future.wait([
      profileFuture,
      gamificationFuture,
      eventsFuture,
      notificationsFuture,
      registrationsFuture,
    ]);
  }

  /// Pull-to-refresh handler that keeps existing data visible while fetching latest
  Future<void> refresh() async {
    state = state.copyWith(isRefreshing: true);
    await loadAll();
    if (mounted) {
      state = state.copyWith(isRefreshing: false);
    }
  }

  /// Reload only profile
  Future<void> retryProfile() async {
    state = state.copyWith(profile: const AsyncValue.loading());
    await _fetchProfile(_loadSeq);
  }

  /// Reload only gamification
  Future<void> retryGamification() async {
    state = state.copyWith(gamification: const AsyncValue.loading());
    await _fetchGamification(_loadSeq);
  }

  /// Reload only upcoming events and registrations
  Future<void> retryEvents() async {
    state = state.copyWith(events: const AsyncValue.loading());
    await Future.wait([_fetchEvents(_loadSeq), _fetchRegistrations(_loadSeq)]);
  }

  /// Reload only registrations
  Future<void> retryRegistrations() async {
    await _fetchRegistrations(_loadSeq);
  }

  Future<void> _fetchProfile(int seq) async {
    try {
      final profile = await _repository.getProfile();
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(profile: AsyncValue.data(profile));
      }
    } catch (e, st) {
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(profile: AsyncValue.error(e, st));
      }
    }
  }

  Future<void> _fetchGamification(int seq) async {
    try {
      final summary =
          await _repository.getGamificationSummary(cycleYear: _cycleYear);
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(gamification: AsyncValue.data(summary));
      }
    } catch (e, st) {
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(gamification: AsyncValue.error(e, st));
      }
    }
  }

  Future<void> _fetchEvents(int seq) async {
    try {
      final events = await _repository.getUpcomingEvents(cycleYear: _cycleYear);
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(events: AsyncValue.data(events));
      }
    } catch (e, st) {
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(events: AsyncValue.error(e, st));
      }
    }
  }

  Future<void> _fetchRegistrations(int seq) async {
    try {
      final regs = await _repository.getRegistrations(cycleYear: _cycleYear);
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(
          registrations: regs,
          clearRegistrationsError: true,
        );
      }
    } catch (e) {
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(registrationsError: e.toString());
      }
    }
  }

  Future<void> _fetchNotifications(int seq) async {
    try {
      final unread = await _repository.getUnreadNotificationCount();
      if (mounted && seq == _loadSeq) {
        state = state.copyWith(unreadNotifications: unread);
      }
    } catch (_) {
      // Non-critical fallback
    }
  }
}

/// Global provider for the HomeController and HomeState
final homeControllerProvider =
    StateNotifierProvider<HomeController, HomeState>((ref) {
  final userId = ref.watch(authControllerProvider.select((s) => s.session?.userId));
  final repository = ref.watch(homeRepositoryProvider);
  final cycleYear = ref.watch(yearFilterProvider);
  return HomeController(
    repository: repository,
    cycleYear: cycleYear,
    loadOnInit: userId != null,
  );
});
