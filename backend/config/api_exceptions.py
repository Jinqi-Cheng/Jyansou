from rest_framework.views import exception_handler


def first_error_message(details):
    if isinstance(details, dict):
        for value in details.values():
            message = first_error_message(value)
            if message:
                return message
    elif isinstance(details, list):
        for value in details:
            message = first_error_message(value)
            if message:
                return message
    elif details:
        return str(details)
    return ""


def jyansou_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    details = response.data
    if isinstance(details, dict) and "detail" in details:
        message = str(details["detail"])
    elif isinstance(details, list) and details:
        message = str(details[0])
    else:
        message = first_error_message(details) or "请求参数或当前状态不符合要求。"

    response.data = {
        "error": {
            "code": getattr(exc, "default_code", "error"),
            "message": message,
            "details": details,
        }
    }
    return response
