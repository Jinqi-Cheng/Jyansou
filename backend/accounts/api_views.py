from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import PlayerTokenAuthentication
from accounts.models import (
    Player,
    PlayerAccessToken,
    WeChatIdentity,
    WeChatRegistrationSession,
)
from accounts.serializers import (
    CurrentVenueUpdateSerializer,
    MeSerializer,
    PlayerSummarySerializer,
    UseDefaultRatingSerializer,
    WeChatLoginSerializer,
    WeChatRegistrationSerializer,
)
from accounts.services import (
    abandon_legacy_claim_and_use_defaults,
    complete_wechat_registration,
)
from accounts.wechat import exchange_login_code


class WeChatLoginAPIView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = WeChatLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        wechat_session = exchange_login_code(serializer.validated_data["code"])

        try:
            identity = WeChatIdentity.objects.select_related(
                "player__current_venue",
                "player__rating_profile",
                "player__statistics",
            ).get(openid=wechat_session["openid"])
        except WeChatIdentity.DoesNotExist:
            _, registration_token = WeChatRegistrationSession.issue(
                openid=wechat_session["openid"],
                unionid=wechat_session.get("unionid"),
            )
            return Response(
                {
                    "registered": False,
                    "registration_token": registration_token,
                    "registration_expires_in": 15 * 60,
                }
            )

        player = identity.player
        if player.status == Player.Status.DISABLED:
            raise PermissionDenied("玩家账号已停用，请联系雀庄工作人员。")

        _, access_token = PlayerAccessToken.issue(player)
        return Response(
            {
                "registered": True,
                "access_token": access_token,
                "player": MeSerializer(player).data,
            }
        )


class WeChatRegistrationAPIView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = WeChatRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        player, access_token = complete_wechat_registration(
            **serializer.validated_data
        )
        player = Player.objects.select_related(
            "current_venue",
            "rating_profile",
            "statistics",
        ).get(pk=player.pk)
        return Response(
            {
                "registered": True,
                "access_token": access_token,
                "player": MeSerializer(player).data,
            },
            status=201,
        )


class PlayerAuthenticatedAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)


class MeAPIView(PlayerAuthenticatedAPIView):
    def get(self, request):
        player = (
            Player.objects.select_related(
                "current_venue",
                "rating_profile",
                "statistics",
            )
            .get(pk=request.user.pk)
        )
        return Response(MeSerializer(player).data)


class UseDefaultRatingAPIView(PlayerAuthenticatedAPIView):
    def post(self, request):
        serializer = UseDefaultRatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        player = abandon_legacy_claim_and_use_defaults(
            player=request.user,
            **serializer.validated_data,
        )
        player = Player.objects.select_related(
            "current_venue",
            "rating_profile",
            "statistics",
        ).get(pk=player.pk)
        return Response(MeSerializer(player).data)


class CurrentVenueAPIView(PlayerAuthenticatedAPIView):
    def update_current_venue(self, request, *, partial):
        serializer = CurrentVenueUpdateSerializer(
            request.user,
            data=request.data,
            partial=partial,
        )
        serializer.is_valid(raise_exception=True)
        player = serializer.save()
        return Response(MeSerializer(player).data)

    def patch(self, request):
        return self.update_current_venue(request, partial=True)

    def put(self, request):
        return self.update_current_venue(request, partial=False)


class PlayerSearchAPIView(generics.ListAPIView):
    authentication_classes = (PlayerTokenAuthentication,)
    serializer_class = PlayerSummarySerializer
    pagination_class = None

    def get_queryset(self):
        keyword = self.request.query_params.get("keyword", "").strip()
        if not keyword or not self.request.user.current_venue_id:
            return Player.objects.none()
        return Player.objects.filter(
            current_venue_id=self.request.user.current_venue_id,
            status=Player.Status.ACTIVE,
            venue_visits__venue_id=self.request.user.current_venue_id,
            venue_visits__checked_out_at__isnull=True,
            player_id__icontains=keyword,
        ).exclude(
            match_participations__is_active=True,
        ).distinct().order_by("player_id")[:20]
