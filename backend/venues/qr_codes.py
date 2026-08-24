from django.core import signing


QR_CODE_PREFIX = "GUMIAO_ATTENDANCE:"
QR_CODE_SALT = "venues.attendance.qr.v1"
CHECK_IN = "CHECK_IN"
CHECK_OUT = "CHECK_OUT"
VALID_ACTIONS = {CHECK_IN, CHECK_OUT}


class InvalidAttendanceQRCode(ValueError):
    pass


def create_attendance_qr_code(*, venue, action):
    if action not in VALID_ACTIONS:
        raise ValueError("Unsupported attendance QR action.")
    version = (
        venue.check_in_qr_version
        if action == CHECK_IN
        else venue.check_out_qr_version
    )
    signed_payload = signing.dumps(
        {
            "venue_id": venue.pk,
            "action": action,
            "version": version,
        },
        salt=QR_CODE_SALT,
        compress=True,
    )
    return f"{QR_CODE_PREFIX}{signed_payload}"


def decode_attendance_qr_code(value):
    if not isinstance(value, str) or not value.startswith(QR_CODE_PREFIX):
        raise InvalidAttendanceQRCode
    try:
        payload = signing.loads(value[len(QR_CODE_PREFIX) :], salt=QR_CODE_SALT)
        venue_id = int(payload["venue_id"])
        version = int(payload["version"])
        action = payload["action"]
    except (signing.BadSignature, KeyError, TypeError, ValueError) as exc:
        raise InvalidAttendanceQRCode from exc
    if venue_id <= 0 or version <= 0 or action not in VALID_ACTIONS:
        raise InvalidAttendanceQRCode
    return {
        "venue_id": venue_id,
        "action": action,
        "version": version,
    }
