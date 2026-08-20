from django.test import TestCase

from venues.models import Venue


class VenueModelTests(TestCase):
    def test_code_is_not_user_editable(self):
        self.assertFalse(Venue._meta.get_field("code").editable)

    def test_code_is_generated_and_unique(self):
        first = Venue.objects.create(name="自动编号一店")
        second = Venue.objects.create(name="自动编号二店")

        self.assertRegex(first.code, r"^GM-V-[0-9A-F]{32}$")
        self.assertRegex(second.code, r"^GM-V-[0-9A-F]{32}$")
        self.assertNotEqual(first.code, second.code)

    def test_code_does_not_change_when_venue_name_changes(self):
        venue = Venue.objects.create(name="改名前")
        original_code = venue.code

        venue.name = "改名后"
        venue.save()

        self.assertEqual(venue.code, original_code)
