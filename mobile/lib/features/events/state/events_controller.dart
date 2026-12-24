import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../core/auth/auth_controller.dart';
import '../../../core/models/event_model.dart';
import '../../../core/models/event_registration_model.dart';
import '../../../core/network/api_client.dart';
import '../../../core/state/year_filter_provider.dart';
import '../data/events_repository.dart';

class EventsState {
  final bool isLoading;
  final bool isLoadingMore;
  final bool hasMore;
  final int currentPage;
  final String? errorMessage;
  final String selectedCategory; // 'ALL', 'EDUCATION', 'MENTORING', 'CAREER'
  final String searchQuery;
  final List<EventModel> events;
  final Map<String, EventRegistrationModel> registrations;

  const EventsState({
    this.isLoading = false,
    this.isLoadingMore = false,
    this.hasMore = false,
    this.currentPage = 1,
    this.errorMessage,
    this.selectedCategory = 'ALL',
    this.searchQuery = '',
    this.events = const [],
    this.registrations = const {},
  });

  EventsState copyWith({
    bool? isLoading,
    bool? isLoadingMore,
    bool? hasMore,
    int? currentPage,
    String? errorMessage,
    String? selectedCategory,
    String? searchQuery,
    List<EventModel>? events,
    Map<String, EventRegistrationModel>? registrations,
  }) {
    return EventsState(
      isLoading: isLoading ?? this.isLoading,
      isLoadingMore: isLoadingMore ?? this.isLoadingMore,
      hasMore: hasMore ?? this.hasMore,
      currentPage: currentPage ?? this.currentPage,
      errorMessage: errorMessage,
      selectedCategory: selectedCategory ?? this.selectedCategory,
      searchQuery: searchQuery ?? this.searchQuery,
      events: events ?? this.events,
      registrations: registrations ?? this.registrations,
    );
  }
}

final eventsControllerProvider =
    StateNotifierProvider<EventsController, EventsState>((ref) {
  final userId = ref.watch(authControllerProvider.select((s) => s.session?.userId));
  final repo = ref.watch(eventsRepositoryProvider);
  final cycleYear = ref.watch(yearFilterProvider);
  return EventsController(
    eventsRepository: repo,
    cycleYear: cycleYear,
    loadOnInit: userId != null,
  );
});

class EventsController extends StateNotifier<EventsState> {
  final EventsRepository _eventsRepository;
  final int? _cycleYear;
  static const int _pageSize = 20;

  EventsController({
    required EventsRepository eventsRepository,
    int? cycleYear,
    EventsState? initialState,
    bool loadOnInit = true,
  })  : _eventsRepository = eventsRepository,
        _cycleYear = cycleYear,
        super(initialState ?? const EventsState(isLoading: false)) {
    if (loadOnInit) {
      loadEvents();
    }
  }

  void setCategory(String category) {
    if (state.selectedCategory == category) return;
    state = state.copyWith(selectedCategory: category);
    loadEvents();
  }

  void setSearchQuery(String query) {
    state = state.copyWith(searchQuery: query);
    loadEvents();
  }

  Future<void> loadEvents() async {
    state = state.copyWith(isLoading: true, errorMessage: null);

    try {
      final categoryFilter =
          state.selectedCategory == 'ALL' ? null : state.selectedCategory;
      final queryFilter =
          state.searchQuery.trim().isEmpty ? null : state.searchQuery.trim();

      final results = await Future.wait([
        _eventsRepository.getEvents(
          category: categoryFilter,
          search: queryFilter,
          cycleYear: _cycleYear,
          page: 1,
          limit: _pageSize,
        ),
        _eventsRepository.getMyRegistrations(cycleYear: _cycleYear),
      ]);

      final eventsList = results[0] as List<EventModel>;
      final regList = results[1] as List<EventRegistrationModel>;
      final regMap = <String, EventRegistrationModel>{};
      for (final r in regList) {
        regMap[r.eventId] = r;
      }

      if (mounted) {
        state = state.copyWith(
          isLoading: false,
          currentPage: 1,
          hasMore: eventsList.length >= _pageSize,
          events: eventsList,
          registrations: regMap,
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
        state = state.copyWith(isLoading: false, errorMessage: e.message);
      }
    } catch (_) {
      if (mounted) {
        state = state.copyWith(
          isLoading: false,
          errorMessage: 'Unable to retrieve event opportunities.',
        );
      }
    }
  }

  Future<void> loadMore() async {
    if (state.isLoading || state.isLoadingMore || !state.hasMore) return;
    state = state.copyWith(isLoadingMore: true);
    try {
      final nextPage = state.currentPage + 1;
      final categoryFilter =
          state.selectedCategory == 'ALL' ? null : state.selectedCategory;
      final queryFilter =
          state.searchQuery.trim().isEmpty ? null : state.searchQuery.trim();
      final more = await _eventsRepository.getEvents(
        category: categoryFilter,
        search: queryFilter,
        cycleYear: _cycleYear,
        page: nextPage,
        limit: _pageSize,
      );
      if (mounted) {
        state = state.copyWith(
          isLoadingMore: false,
          currentPage: nextPage,
          hasMore: more.length >= _pageSize,
          events: [...state.events, ...more],
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
        state = state.copyWith(isLoadingMore: false, errorMessage: e.message);
      }
    } catch (_) {
      if (mounted) {
        state = state.copyWith(isLoadingMore: false);
      }
    }
  }

  Future<bool> register(String eventId) async {
    try {
      await _eventsRepository.registerForEvent(eventId);
      await loadEvents();
      return true;
    } on ApiException catch (e) {
      if (mounted) {
        state = state.copyWith(errorMessage: e.message);
      }
      return false;
    } catch (_) {
      if (mounted) {
        state = state.copyWith(
          errorMessage: 'Failed to register for event. Please try again.',
        );
      }
      return false;
    }
  }

  Future<bool> withdraw(String registrationId) async {
    try {
      await _eventsRepository.withdrawRegistration(registrationId);
      await loadEvents();
      return true;
    } on ApiException catch (e) {
      if (mounted) {
        state = state.copyWith(errorMessage: e.message);
      }
      return false;
    } catch (_) {
      if (mounted) {
        state = state.copyWith(
          errorMessage: 'Failed to withdraw registration. Please try again.',
        );
      }
      return false;
    }
  }

  Future<void> refresh() async {
    await loadEvents();
  }
}
