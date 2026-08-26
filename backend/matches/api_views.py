from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import PlayerTokenAuthentication
from matches.models import Match
from matches.serializers import (
    MatchCreateSerializer,
    MatchRecordSerializer,
    MatchSerializer,
    ScoreSubmissionSerializer,
)


class PlayerMatchAPIView(APIView):
    authentication_classes = (PlayerTokenAuthentication,)


class MatchCreateAPIView(PlayerMatchAPIView):
    def post(self, request):
        serializer = MatchCreateSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        match = serializer.save()
        return Response(MatchSerializer(match).data, status=status.HTTP_201_CREATED)


class CurrentMatchAPIView(PlayerMatchAPIView):
    def get(self, request):
        match = (
            Match.objects.filter(
                participants__player=request.user,
                participants__is_active=True,
                status=Match.Status.IN_PROGRESS,
            )
            .select_related("venue", "created_by")
            .prefetch_related("participants__player")
            .first()
        )
        return Response(MatchSerializer(match).data if match else None)


class MatchDetailAPIView(PlayerMatchAPIView):
    def get(self, request, match_id):
        match = generics.get_object_or_404(
            Match.objects.filter(participants__player=request.user)
            .select_related("venue", "created_by")
            .prefetch_related("participants__player"),
            pk=match_id,
        )
        return Response(MatchSerializer(match).data)


class SubmitScoresAPIView(PlayerMatchAPIView):
    def post(self, request, match_id):
        serializer = ScoreSubmissionSerializer(
            data=request.data,
            context={"request": request, "match_id": match_id},
        )
        serializer.is_valid(raise_exception=True)
        match = serializer.save()
        return Response(MatchSerializer(match).data)


class RecordListAPIView(generics.ListAPIView):
    authentication_classes = (PlayerTokenAuthentication,)
    serializer_class = MatchRecordSerializer

    def get_queryset(self):
        return (
            Match.objects.filter(
                participants__player=self.request.user,
                status=Match.Status.COMPLETED,
                is_valid=True,
            )
            .select_related("venue", "created_by")
            .prefetch_related("participants__player")
            .order_by("-started_at")
        )
