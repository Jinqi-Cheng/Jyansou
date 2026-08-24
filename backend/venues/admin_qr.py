import base64
from io import BytesIO


def qr_code_data_uri(value):
    import qrcode

    stream = BytesIO()
    image = qrcode.make(
        value,
        box_size=10,
        border=4,
    )
    image.save(stream, format="PNG")
    encoded = base64.b64encode(stream.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
