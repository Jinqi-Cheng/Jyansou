from rest_framework.renderers import BrowsableAPIRenderer, JSONRenderer


class UTF8JSONRenderer(JSONRenderer):
    """Declare UTF-8 explicitly for older HTTP clients such as PowerShell 5.1."""

    charset = "utf-8"


class UTF8BrowsableAPIRenderer(BrowsableAPIRenderer):
    charset = "utf-8"
