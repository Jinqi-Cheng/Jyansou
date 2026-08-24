from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import PlayerTokenAuthentication
from venues.models import Venue
from venues.serializers import (
    AttendanceScanSerializer,
    VenueSerializer,
    VenueVisitSerializer,
)
from venues.services import (
    check_in_player,
    check_out_player,
    get_current_visit,
    get_latest_visit,
)


class VenueListAPIView(ListAPIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)
    serializer_class = VenueSerializer
    pagination_class = None

    def get_queryset(self):
        return Venue.objects.filter(status=Venue.Status.ACTIVE)


class PlayerAttendanceAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)

    def get(self, request):
        visit = get_current_visit(request.user)
        attendance_status = "CHECKED_IN" if visit else "CHECKED_OUT"
        if visit is None:
            visit = get_latest_visit(request.user)
        return Response(
            {
                "status": attendance_status,
                "visit": VenueVisitSerializer(visit).data if visit else None,
            }
        )


class PlayerCheckInAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)

    def post(self, request):
        serializer = AttendanceScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        visit = check_in_player(
            player=request.user,
            qr_code=serializer.validated_data["qr_code"],
        )
        return Response(
            {
                "status": "CHECKED_IN",
                "visit": VenueVisitSerializer(visit).data,
            },
            status=status.HTTP_201_CREATED,
        )


class PlayerCheckOutAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)

    def post(self, request):
        serializer = AttendanceScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        visit = check_out_player(
            player=request.user,
            qr_code=serializer.validated_data["qr_code"],
        )
        return Response(
            {
                "status": "CHECKED_OUT",
                "visit": VenueVisitSerializer(visit).data,
            }
        )
