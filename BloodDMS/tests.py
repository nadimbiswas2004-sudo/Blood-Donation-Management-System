from django.test import TestCase
from django.urls import reverse

from .models import (
    BloodNotification,
    BloodRequest,
    ImportedDonor,
    Register,
    UploadedDonorFile,
)


class DonorUploadAccessTests(TestCase):
    def create_user(self, username, **flags):
        return Register.objects.create_user(
            username=username,
            password="test-password",
            whatsapp_number="123456789",
            address="Test address",
            blood_group="A+",
            **flags,
        )

    def test_normal_user_cannot_access_upload_page(self):
        user = self.create_user("regular")
        self.client.force_login(user)

        response = self.client.get(reverse("upload_donors"))

        self.assertRedirects(response, reverse("home"))

    def test_moderator_can_upload_and_see_dashboard_link(self):
        moderator = self.create_user("moderator", is_staff=True)
        self.client.force_login(moderator)

        upload_response = self.client.get(reverse("upload_donors"))
        dashboard_response = self.client.get(reverse("admin_dashboard"))

        self.assertEqual(upload_response.status_code, 200)
        self.assertContains(upload_response, "Delete All Donors")
        self.assertContains(upload_response, "Remove Duplicates")
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertContains(dashboard_response, reverse("upload_donors"))
        self.assertNotContains(dashboard_response, "Manage User Roles")

    def test_moderator_cannot_change_user_roles(self):
        moderator = self.create_user("moderator", is_staff=True)
        target = self.create_user("target")
        self.client.force_login(moderator)

        response = self.client.post(
            reverse("admin_dashboard"),
            {"user_id": target.pk, "role": "admin"},
        )

        target.refresh_from_db()
        self.assertRedirects(response, reverse("admin_dashboard"))
        self.assertFalse(target.is_staff)
        self.assertFalse(target.is_superuser)

    def test_admin_can_access_upload_and_role_management(self):
        admin = self.create_user(
            "admin",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(admin)

        self.assertEqual(self.client.get(reverse("upload_donors")).status_code, 200)
        self.assertContains(
            self.client.get(reverse("admin_dashboard")),
            "Manage User Roles",
        )

    def test_moderator_can_delete_one_imported_donor(self):
        moderator = self.create_user("moderator", is_staff=True)
        donor = ImportedDonor.objects.create(name="Alice", blood_group="A+")
        self.client.force_login(moderator)

        self.assertContains(
            self.client.get(reverse("upload_donors")),
            'name="action" value="delete_donor"',
        )
        self.assertContains(
            self.client.get(reverse("upload_donors")),
            reverse("edit_imported_donor", kwargs={"donor_id": donor.pk}),
        )

        response = self.client.post(
            reverse("upload_donors"),
            {"action": "delete_donor", "donor_id": donor.pk},
        )

        self.assertRedirects(response, reverse("upload_donors"))
        self.assertFalse(ImportedDonor.objects.filter(pk=donor.pk).exists())

    def test_moderator_can_edit_imported_donor_details(self):
        moderator = self.create_user("moderator", is_staff=True)
        donor = ImportedDonor.objects.create(
            name="Alice",
            blood_group="A+",
            phone="0123",
            address="Old address",
        )
        self.client.force_login(moderator)

        response = self.client.post(
            reverse("edit_imported_donor", kwargs={"donor_id": donor.pk}),
            {
                "name": "Alice Smith",
                "blood_group": "B+",
                "phone": "0456",
                "address": "New address",
            },
        )

        donor.refresh_from_db()
        self.assertRedirects(response, reverse("upload_donors"))
        self.assertEqual(donor.name, "Alice Smith")
        self.assertEqual(donor.blood_group, "B+")
        self.assertEqual(donor.phone, "0456")
        self.assertEqual(donor.address, "New address")

    def test_invalid_edit_does_not_change_imported_donor(self):
        moderator = self.create_user("moderator", is_staff=True)
        donor = ImportedDonor.objects.create(name="Alice", blood_group="A+")
        self.client.force_login(moderator)

        response = self.client.post(
            reverse("edit_imported_donor", kwargs={"donor_id": donor.pk}),
            {
                "name": "Alice",
                "blood_group": "INVALID",
                "phone": "",
                "address": "",
            },
        )

        donor.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(donor.blood_group, "A+")

    def test_regular_user_cannot_edit_imported_donor(self):
        user = self.create_user("regular")
        donor = ImportedDonor.objects.create(name="Alice", blood_group="A+")
        self.client.force_login(user)

        response = self.client.post(
            reverse("edit_imported_donor", kwargs={"donor_id": donor.pk}),
            {
                "name": "Changed",
                "blood_group": "B+",
                "phone": "",
                "address": "",
            },
        )

        donor.refresh_from_db()
        self.assertRedirects(response, reverse("home"))
        self.assertEqual(donor.name, "Alice")

    def test_delete_all_removes_imported_donors_and_preserves_upload_history(self):
        moderator = self.create_user("moderator", is_staff=True)
        uploaded_file = UploadedDonorFile.objects.create(
            original_name="donors.xlsx",
            file_type="xlsx",
        )
        ImportedDonor.objects.create(
            name="Alice",
            blood_group="A+",
            source_file=uploaded_file,
        )
        self.client.force_login(moderator)

        response = self.client.post(
            reverse("upload_donors"),
            {"action": "delete_all"},
        )

        self.assertRedirects(response, reverse("upload_donors"))
        self.assertFalse(ImportedDonor.objects.exists())
        self.assertTrue(UploadedDonorFile.objects.filter(pk=uploaded_file.pk).exists())

    def test_remove_duplicates_keeps_oldest_matching_name_and_group(self):
        moderator = self.create_user("moderator", is_staff=True)
        original = ImportedDonor.objects.create(
            name="Alice Smith",
            blood_group="A+",
        )
        duplicate = ImportedDonor.objects.create(
            name=" alice   smith ",
            blood_group="A+",
        )
        different_group = ImportedDonor.objects.create(
            name="Alice Smith",
            blood_group="A-",
        )
        self.client.force_login(moderator)

        response = self.client.post(
            reverse("upload_donors"),
            {"action": "remove_duplicates"},
        )

        self.assertRedirects(response, reverse("upload_donors"))
        self.assertTrue(ImportedDonor.objects.filter(pk=original.pk).exists())
        self.assertFalse(ImportedDonor.objects.filter(pk=duplicate.pk).exists())
        self.assertTrue(ImportedDonor.objects.filter(pk=different_group.pk).exists())

    def test_regular_user_cannot_delete_imported_donors(self):
        user = self.create_user("regular")
        donor = ImportedDonor.objects.create(name="Alice", blood_group="A+")
        self.client.force_login(user)

        response = self.client.post(
            reverse("upload_donors"),
            {"action": "delete_all"},
        )

        self.assertRedirects(response, reverse("home"))
        self.assertTrue(ImportedDonor.objects.filter(pk=donor.pk).exists())

    def test_blood_search_remains_view_only(self):
        response = self.client.get(reverse("blood_search"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Delete All Donors")
        self.assertNotContains(response, "Remove Duplicates")
        self.assertContains(response, reverse("all_blood_donors"))


class UploadedDonorListingTests(TestCase):
    def test_home_page_links_to_uploaded_donors(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, reverse("all_blood_donors"))
        self.assertContains(response, "Uploaded Donors")

    def test_uploaded_donors_page_is_public_and_shows_donor_details(self):
        ImportedDonor.objects.create(
            name="Alice Smith",
            blood_group="A+",
            phone="0123456789",
            address="Dhaka",
        )

        response = self.client.get(reverse("all_blood_donors"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Alice Smith")
        self.assertContains(response, "0123456789")
        self.assertContains(response, "Dhaka")

    def test_uploaded_donors_page_filters_by_group_and_search(self):
        ImportedDonor.objects.create(name="Alice Smith", blood_group="A+")
        ImportedDonor.objects.create(name="Bob Jones", blood_group="B+")

        response = self.client.get(
            reverse("all_blood_donors"),
            {"blood_group": "A+", "q": "Alice"},
        )

        self.assertContains(response, "Alice Smith")
        self.assertNotContains(response, "Bob Jones")


class RegisteredDonorDeletionTests(TestCase):
    def create_user(self, username, **flags):
        return Register.objects.create_user(
            username=username,
            password="test-password",
            whatsapp_number="123456789",
            address="Test address",
            blood_group="A+",
            is_donor=True,
            **flags,
        )

    def test_only_admin_sees_registered_donor_delete_button(self):
        donor = self.create_user("donor")
        delete_url = reverse("delete_registered_donor", kwargs={"donor_id": donor.pk})

        self.assertNotContains(self.client.get(reverse("blood_search")), "Delete")

        moderator = self.create_user("moderator", is_staff=True)
        self.client.force_login(moderator)
        self.assertNotContains(self.client.get(reverse("blood_search")), delete_url)

        admin = self.create_user("admin", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(reverse("blood_search"))
        self.assertContains(response, delete_url)
        self.assertContains(response, "Delete")

    def test_admin_can_delete_registered_donor(self):
        admin = self.create_user("admin", is_staff=True, is_superuser=True)
        donor = self.create_user("donor")
        self.client.force_login(admin)

        response = self.client.post(
            reverse("delete_registered_donor", kwargs={"donor_id": donor.pk})
        )

        self.assertRedirects(response, reverse("blood_search"))
        self.assertFalse(Register.objects.filter(pk=donor.pk).exists())

    def test_moderator_cannot_delete_registered_donor(self):
        moderator = self.create_user("moderator", is_staff=True)
        donor = self.create_user("donor")
        self.client.force_login(moderator)

        response = self.client.post(
            reverse("delete_registered_donor", kwargs={"donor_id": donor.pk})
        )

        self.assertRedirects(response, reverse("home"))
        self.assertTrue(Register.objects.filter(pk=donor.pk).exists())

    def test_delete_registered_donor_requires_post(self):
        admin = self.create_user("admin", is_staff=True, is_superuser=True)
        donor = self.create_user("donor")
        self.client.force_login(admin)

        response = self.client.get(
            reverse("delete_registered_donor", kwargs={"donor_id": donor.pk})
        )

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Register.objects.filter(pk=donor.pk).exists())


class NotificationDeletionTests(TestCase):
    def create_user(self, username):
        return Register.objects.create_user(
            username=username,
            password="test-password",
            whatsapp_number="123456789",
            address="Test address",
            blood_group="A+",
        )

    def create_notification(self, donor):
        requester = self.create_user(f"requester-{donor.username}")
        blood_request = BloodRequest.objects.create(
            patient_problem="Test",
            blood_amount=1,
            blood_group="A+",
            required_date="2026-12-20",
            required_time="12:00",
            phone_number="123456789",
            hospital_name="Test hospital",
            requested_by=requester,
        )
        return BloodNotification.objects.create(
            donor=donor,
            blood_request=blood_request,
            message="Blood needed",
        )

    def test_notification_page_has_single_and_delete_all_buttons(self):
        user = self.create_user("donor")
        notification = self.create_notification(user)
        self.client.force_login(user)

        response = self.client.get(reverse("notifications"))

        self.assertContains(
            response,
            reverse("delete_notification", kwargs={"notification_id": notification.pk}),
        )
        self.assertContains(response, reverse("delete_all_notifications"))
        self.assertContains(response, "Delete All Notifications")

    def test_user_can_delete_only_their_own_notification(self):
        user = self.create_user("donor")
        other_user = self.create_user("other-donor")
        notification = self.create_notification(user)
        other_notification = self.create_notification(other_user)
        self.client.force_login(user)

        response = self.client.post(
            reverse("delete_notification", kwargs={"notification_id": notification.pk})
        )

        self.assertRedirects(response, reverse("notifications"))
        self.assertFalse(BloodNotification.objects.filter(pk=notification.pk).exists())
        self.assertTrue(
            BloodNotification.objects.filter(pk=other_notification.pk).exists()
        )

    def test_delete_all_removes_only_current_users_notifications(self):
        user = self.create_user("donor")
        other_user = self.create_user("other-donor")
        notification = self.create_notification(user)
        other_notification = self.create_notification(other_user)
        self.client.force_login(user)

        response = self.client.post(reverse("delete_all_notifications"))

        self.assertRedirects(response, reverse("notifications"))
        self.assertFalse(BloodNotification.objects.filter(pk=notification.pk).exists())
        self.assertTrue(
            BloodNotification.objects.filter(pk=other_notification.pk).exists()
        )

    def test_notification_deletion_requires_post(self):
        user = self.create_user("donor")
        notification = self.create_notification(user)
        self.client.force_login(user)

        response = self.client.get(
            reverse("delete_notification", kwargs={"notification_id": notification.pk})
        )

        self.assertEqual(response.status_code, 405)
        self.assertTrue(BloodNotification.objects.filter(pk=notification.pk).exists())
