from django.urls import path

from accounts.api_views import (
    CurrentVenueAPIView,
    MeAPIView,
    PlayerSearchAPIView,
    UseDefaultRatingAPIView,
    WeChatLoginAPIView,
    WeChatRegistrationAPIView,
)
from matches.api_views import (
    CurrentMatchAPIView,
    MatchCreateAPIView,
    MatchDetailAPIView,
    RecordListAPIView,
    SubmitScoresAPIView,
)
from ratings.api_views import (
    FortuneRankingAPIView,
    RecordSummaryAPIView,
    StatisticsAPIView,
    VenueRankingAPIView,
)
from venues.api_views import (
    PlayerAttendanceAPIView,
    PlayerCheckInAPIView,
    PlayerCheckOutAPIView,
    VenueListAPIView,
)
from broadcasts.api_views import BroadcastAckAPIView, BroadcastClaimAPIView, BroadcastResumeAPIView


urlpatterns = [
    path("auth/wechat/login/", WeChatLoginAPIView.as_view(), name="wechat-login"),
    path(
        "auth/wechat/register/",
        WeChatRegistrationAPIView.as_view(),
        name="wechat-register",
    ),
    path("venues/", VenueListAPIView.as_view(), name="venue-list"),
    path("attendance/", PlayerAttendanceAPIView.as_view(), name="attendance-status"),
    path("attendance/check-in/", PlayerCheckInAPIView.as_view(), name="attendance-check-in"),
    path("attendance/check-out/", PlayerCheckOutAPIView.as_view(), name="attendance-check-out"),
    path("me/", MeAPIView.as_view(), name="player-me"),
    path(
        "me/use-default-rating/",
        UseDefaultRatingAPIView.as_view(),
        name="player-use-default-rating",
    ),
    path(
        "me/current-venue/",
        CurrentVenueAPIView.as_view(),
        name="player-current-venue",
    ),
    path("players/", PlayerSearchAPIView.as_view(), name="player-search"),
    path("matches/", MatchCreateAPIView.as_view(), name="match-create"),
    path(
        "matches/current/",
        CurrentMatchAPIView.as_view(),
        name="match-current",
    ),
    path(
        "matches/<uuid:match_id>/",
        MatchDetailAPIView.as_view(),
        name="match-detail",
    ),
    path(
        "matches/<uuid:match_id>/scores/",
        SubmitScoresAPIView.as_view(),
        name="match-submit-scores",
    ),
    path("records/", RecordListAPIView.as_view(), name="record-list"),
    path(
        "records/summary/",
        RecordSummaryAPIView.as_view(),
        name="record-summary",
    ),
    path(
        "records/players/<str:player_id>/",
        RecordSummaryAPIView.as_view(),
        name="player-record-summary",
    ),
    path("statistics/", StatisticsAPIView.as_view(), name="statistics"),
    path("rankings/venue/", VenueRankingAPIView.as_view(), name="venue-ranking"),
    path("rankings/fortune/", FortuneRankingAPIView.as_view(), name="fortune-ranking"),
    path(
        "bot/messages/resume/",
        BroadcastResumeAPIView.as_view(),
        name="bot-message-resume",
    ),
    path(
        "bot/messages/claim/",
        BroadcastClaimAPIView.as_view(),
        name="bot-message-claim",
    ),
    path(
        "bot/messages/<uuid:message_id>/ack/",
        BroadcastAckAPIView.as_view(),
        name="bot-message-ack",
    ),
]
