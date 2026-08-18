from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny

from venues.models import Venue
from venues.serializers import VenueSerializer


class VenueListAPIView(ListAPIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)
    serializer_class = VenueSerializer
    pagination_class = None

    def get_queryset(self):
        return Venue.objects.filter(status=Venue.Status.ACTIVE)
