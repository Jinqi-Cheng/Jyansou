from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import PlayerTokenAuthentication
from accounts.models import Player
from ratings.serializers import PlayerStatisticsSerializer, RatingProfileSerializer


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
