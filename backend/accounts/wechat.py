import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings
from rest_framework.exceptions import APIException, AuthenticationFailed


class WeChatServiceUnavailable(APIException):
    status_code = 503
    default_detail = "微信登录服务暂未配置，请联系管理员。"
    default_code = "wechat_not_configured"


class WeChatUpstreamError(APIException):
    status_code = 502
    default_detail = "微信登录服务暂时不可用，请稍后重试。"
    default_code = "wechat_upstream_error"


def exchange_login_code(code: str) -> dict:
    app_id = settings.WECHAT_MINIPROGRAM_APP_ID
    app_secret = settings.WECHAT_MINIPROGRAM_APP_SECRET
    if not app_id or not app_secret:
        raise WeChatServiceUnavailable()

    query = urlencode(
        {
            "appid": app_id,
            "secret": app_secret,
            "js_code": code,
            "grant_type": "authorization_code",
        }
    )
    url = f"https://api.weixin.qq.com/sns/jscode2session?{query}"

    try:
        with urlopen(url, timeout=8) as response:  # noqa: S310
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise WeChatUpstreamError() from exc

    if payload.get("errcode"):
        raise AuthenticationFailed("微信登录凭证无效或已过期，请重新登录。")
    if not payload.get("openid"):
        raise WeChatUpstreamError()
    return payload
