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
