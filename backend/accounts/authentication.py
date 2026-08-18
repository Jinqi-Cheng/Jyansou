from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from accounts.models import PlayerAccessToken


class PlayerTokenAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        authorization = request.headers.get("Authorization", "")
        parts = authorization.split()
        if not parts:
            return None
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise AuthenticationFailed("登录凭证格式不正确。")

        raw_token = parts[1]
        try:
            token = PlayerAccessToken.objects.select_related("player").get(
                token_hash=PlayerAccessToken.hash_token(raw_token)
            )
        except PlayerAccessToken.DoesNotExist as exc:
            raise AuthenticationFailed("登录凭证无效。") from exc

        if not token.is_active:
            raise AuthenticationFailed("登录凭证已过期或已撤销。")
        if token.player.status == token.player.Status.DISABLED:
            raise AuthenticationFailed("玩家账号已停用。")

        PlayerAccessToken.objects.filter(pk=token.pk).update(
            last_used_at=timezone.now()
        )
        return token.player, token

    def authenticate_header(self, request):
        return self.keyword
