from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from broadcasts.authentication import BotTokenAuthentication
from broadcasts.services import acknowledge_message, claim_next_message, resume_broadcasts


class BroadcastResumeAPIView(APIView):
    authentication_classes = (BotTokenAuthentication,)
    permission_classes = ()

    def post(self, request):
        return Response({"recovery_protocol": 1, "skipped": resume_broadcasts()})


class BroadcastAckSerializer(serializers.Serializer):
    lease_token = serializers.UUIDField()
    success = serializers.BooleanField()
    error = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class BroadcastClaimAPIView(APIView):
    authentication_classes = (BotTokenAuthentication,)
    permission_classes = ()

    def post(self, request):
        message = claim_next_message()
        if message is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(
            {
                "id": str(message.pk),
                "lease_token": str(message.lease_token),
                "event_type": message.event_type,
                "target_group": message.target_group,
                "content": message.content,
                "attempt": message.attempts,
                "created_at": message.created_at,
            }
        )


class BroadcastAckAPIView(APIView):
    authentication_classes = (BotTokenAuthentication,)
    permission_classes = ()

    def post(self, request, message_id):
        serializer = BroadcastAckSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = acknowledge_message(
            message_id=message_id,
            lease_token=serializer.validated_data["lease_token"],
            success=serializer.validated_data["success"],
            error=serializer.validated_data.get("error", ""),
        )
        if result is None:
            return Response({"detail": "播报消息不存在。"}, status=404)
        if result is False:
            return Response({"detail": "播报消息租约已失效。"}, status=409)
        return Response({"status": result.status})
