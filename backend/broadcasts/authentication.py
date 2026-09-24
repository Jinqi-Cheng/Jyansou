import secrets

from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class BotPrincipal:
    is_authenticated = True
    is_anonymous = False

    def __str__(self):
        return "wechat-bot"


class BotTokenAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        configured_token = settings.WECHAT_BOT_API_TOKEN
        if not configured_token:
            raise AuthenticationFailed("Bot 服务尚未配置。")

        authorization = request.headers.get("Authorization", "")
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise AuthenticationFailed("Bot 凭证格式不正确。")
        if not secrets.compare_digest(parts[1], configured_token):
            raise AuthenticationFailed("Bot 凭证无效。")
        return BotPrincipal(), parts[1]

    def authenticate_header(self, request):
        return self.keyword
