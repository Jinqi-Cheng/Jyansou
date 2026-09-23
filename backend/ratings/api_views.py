from rest_framework.response import Response
from rest_framework.generics import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.views import APIView

from accounts.authentication import PlayerTokenAuthentication
from accounts.models import Player
from ratings.serializers import (
    PlayerRecordSummarySerializer,
    PlayerStatisticsSerializer,
    RatingProfileSerializer,
)
from ratings.services import build_fortune_ranking, build_venue_ranking


class StatisticsAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)

    def get(self, request):
        player = Player.objects.select_related(
            "rating_profile",
            "statistics",
        ).get(pk=request.user.pk)
        return Response(
            {
                "rating": RatingProfileSerializer(player.rating_profile).data,
                "statistics": PlayerStatisticsSerializer(player.statistics).data,
            }
        )


class RecordSummaryAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)

    def get(self, request, player_id=None):
        if request.user.status != Player.Status.ACTIVE:
            raise PermissionDenied("只有状态正常的玩家可以查看战绩。")
        queryset = Player.objects.filter(status=Player.Status.ACTIVE).select_related(
            "current_venue",
            "rating_profile",
            "statistics",
        )
        player = (
            get_object_or_404(queryset, player_id__iexact=player_id)
            if player_id
            else get_object_or_404(queryset, pk=request.user.pk)
        )
        return Response(PlayerRecordSummarySerializer(player).data)


class VenueRankingAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)

    def get(self, request):
        if request.user.status != Player.Status.ACTIVE:
            raise PermissionDenied("只有状态正常的玩家可以查看雀庄排名。")
        target_player_id = request.query_params.get("player_id", "").strip()
        player_queryset = Player.objects.filter(
            status=Player.Status.ACTIVE,
        ).select_related("current_venue")
        player = (
            get_object_or_404(player_queryset, player_id__iexact=target_player_id)
            if target_player_id
            else get_object_or_404(player_queryset, pk=request.user.pk)
        )
        if not player.current_venue_id:
            raise PermissionDenied("请先选择当前雀庄。")
        return Response(
            {
                "venue": {
                    "id": player.current_venue_id,
                    "name": player.current_venue.name,
                },
                "players": build_venue_ranking(
                    player,
                    current_player=request.user,
                ),
            }
        )


class FortuneRankingAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)

    def get(self, request):
        if request.user.status != Player.Status.ACTIVE:
            raise PermissionDenied("只有状态正常的玩家可以查看福星榜。")
        return Response({"players": build_fortune_ranking(request.user)})
