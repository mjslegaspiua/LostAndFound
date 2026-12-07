import base64
import json
import time
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Category, ClaimRequest, ItemActionLog, LostFoundItem, UserProfile, set_user_role


class AuthenticationTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(
            username='student1',
            password='student123',
            email='student1@ua.edu.ph',
        )

    def test_login_page_renders_required_elements_and_styles(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for token in [
            'id="id_username"',
            'id="id_password"',
            'id="btn-login"',
            '@keyframes fadeUp',
            '.portal-card',
            'UA ASSUMPTIONFIND',
            'C-PEITEL2B',
        ]:
            self.assertIn(token, html)
        self.assertNotIn('admin123', html)
        self.assertNotIn('student123', html)

    def test_register_page_renders_required_elements(self):
        response = self.client.get(reverse('register'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for token in ['id="id_username"', 'id="btn-register"']:
            self.assertIn(token, html)
        self.assertNotIn('admin123', html)
        self.assertNotIn('student123', html)

    def test_invalid_login_shows_error_alert(self):
        response = self.client.post(
            reverse('login'),
            {'username': 'student1', 'password': 'wrongpassword'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'alert-danger')

    def test_valid_login_and_logout_flow(self):
        response = self.client.post(
            reverse('login'),
            {'username': 'student1', 'password': 'student123'},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="btn-logout"')
        self.assertContains(response, 'id="nav-create-item"')
        self.assertContains(response, 'student1')
        self.assertContains(response, 'alert-success')

        logout_response = self.client.post(reverse('logout'), follow=True)
        self.assertEqual(logout_response.status_code, 200)
        self.assertRedirects(logout_response, reverse('login'))
        self.assertContains(logout_response, 'You have been signed out.')

    def test_register_creates_user_and_redirects_to_login(self):
        response = self.client.post(
            reverse('register'),
            {
                'username': 'newstudent',
                'first_name': 'Maria',
                'last_name': 'Santos',
                'email': 'msantos@ua.edu.ph',
                'password1': 'UaPortal2026!',
                'password2': 'UaPortal2026!',
            },
            follow=True,
        )
        self.assertRedirects(response, reverse('login'))
        self.assertTrue(User.objects.filter(username='newstudent').exists())
        self.assertContains(response, 'alert-success')


class PortalCrudAndClaimsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin',
            password='admin123',
            is_staff=True,
            is_superuser=True,
        )
        self.owner = User.objects.create_user(
            username='student1',
            password='student123',
        )
        self.other_student = User.objects.create_user(
            username='student2',
            password='student123',
        )
        self.electronics = Category.objects.create(name='Electronics')
        self.wallets = Category.objects.create(name='Bags & Wallets')

        self.item = LostFoundItem.objects.create(
            title='White Wireless Earbuds',
            category=self.electronics,
            report_type=LostFoundItem.REPORT_TYPE_FOUND,
            status=LostFoundItem.STATUS_UNCLAIMED,
            location='UA Library',
            date_reported=timezone.localdate(),
            description='Found on the second floor reading table near the window.',
            verification_hint='Describe the sticker on the charging case.',
            reported_by=self.owner,
        )

    def test_protected_views_require_login(self):
        for url in [
            reverse('dashboard'),
            reverse('item_list'),
            reverse('item_create'),
            reverse('item_detail', args=[self.item.pk]),
            reverse('item_update', args=[self.item.pk]),
            reverse('item_delete', args=[self.item.pk]),
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn('/login/', response['Location'])

    def test_dashboard_kpi_counts(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_items'], 1)
        self.assertEqual(response.context['unclaimed_items'], 1)
        self.assertEqual(response.context['pending_claims'], 0)
        self.assertEqual(response.context['returned_items'], 0)
        self.assertContains(response, 'id="nav-create-item"')

    def test_item_list_search_and_filters(self):
        LostFoundItem.objects.create(
            title='Black Leather Wallet',
            category=self.wallets,
            report_type=LostFoundItem.REPORT_TYPE_LOST,
            status=LostFoundItem.STATUS_RETURNED,
            location='Main Canteen',
            date_reported=timezone.localdate(),
            description='Lost near the lunch counter at noon.',
            verification_hint='Name two cards inside the wallet.',
            reported_by=self.admin,
        )
        self.client.force_login(self.owner)

        r = self.client.get(reverse('item_list'), {'q': 'Wallet'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context['items']), 1)
        self.assertContains(r, 'Black Leather Wallet')

        r = self.client.get(
            reverse('item_list'),
            {
                'category': self.electronics.pk,
                'report_type': 'FOUND',
                'status': 'UNCLAIMED',
            },
        )
        self.assertEqual(len(r.context['items']), 1)
        self.assertContains(r, 'White Wireless Earbuds')

    def test_item_create_and_validation(self):
        self.client.force_login(self.owner)
        get_resp = self.client.get(reverse('item_create'))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'id="btn-save-item"')

        # Future date rejected
        bad_resp = self.client.post(
            reverse('item_create'),
            {
                'title': 'Blue Tumbler',
                'category': self.wallets.pk,
                'report_type': 'FOUND',
                'status': 'UNCLAIMED',
                'location': 'Building A',
                'date_reported': (timezone.localdate() + timedelta(days=2)).isoformat(),
                'description': 'Found in Room A-204 after afternoon class.',
                'verification_hint': 'Sticker color near base',
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, 'Date reported cannot be in the future.')

        # Valid create
        ok_resp = self.client.post(
            reverse('item_create'),
            {
                'title': 'Blue Insulated Tumbler',
                'category': self.wallets.pk,
                'report_type': 'FOUND',
                'status': 'UNCLAIMED',
                'location': 'Building A',
                'date_reported': timezone.localdate().isoformat(),
                'description': 'Found in Room A-204 after afternoon class.',
                'verification_hint': 'Sticker color near base',
            },
            follow=True,
        )
        new_item = LostFoundItem.objects.get(title='Blue Insulated Tumbler')
        self.assertEqual(new_item.reported_by, self.owner)
        self.assertTrue(new_item.tracking_code.startswith('UA-LF-'))
        self.assertRedirects(ok_resp, reverse('item_detail', args=[new_item.pk]))
        self.assertContains(ok_resp, 'id="item-qrcode"')
        self.assertContains(ok_resp, 'qrcode.min.js')

    def test_item_update_permissions_and_save(self):
        # Unauthorized student blocked
        self.client.force_login(self.other_student)
        blocked = self.client.get(reverse('item_update', args=[self.item.pk]), follow=True)
        self.assertRedirects(blocked, reverse('item_detail', args=[self.item.pk]))
        self.assertContains(blocked, 'You do not have permission to edit this item.')
        self.assertNotContains(blocked, 'id="btn-edit-item"')

        # Owner can update
        self.client.force_login(self.owner)
        detail = self.client.get(reverse('item_detail', args=[self.item.pk]))
        self.assertContains(detail, 'id="btn-edit-item"')
        self.assertContains(detail, 'id="btn-delete-item"')

        updated = self.client.post(
            reverse('item_update', args=[self.item.pk]),
            {
                'title': 'White Wireless Earbuds (Updated)',
                'category': self.electronics.pk,
                'report_type': 'FOUND',
                'status': 'UNCLAIMED',
                'location': 'UA Library 2F',
                'date_reported': timezone.localdate().isoformat(),
                'description': 'Found on the second floor reading table near the window.',
                'verification_hint': 'Describe the sticker on the charging case.',
            },
            follow=True,
        )
        self.assertRedirects(updated, reverse('item_detail', args=[self.item.pk]))
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, 'White Wireless Earbuds (Updated)')
        self.assertEqual(self.item.location, 'UA Library 2F')

    def test_item_delete_permissions_and_confirmation(self):
        self.client.force_login(self.other_student)
        blocked = self.client.post(reverse('item_delete', args=[self.item.pk]), follow=True)
        self.assertRedirects(blocked, reverse('item_detail', args=[self.item.pk]))
        self.assertContains(blocked, 'You do not have permission to delete this item.')
        self.assertTrue(LostFoundItem.objects.filter(pk=self.item.pk).exists())

        self.client.force_login(self.admin)
        confirm = self.client.get(reverse('item_delete', args=[self.item.pk]))
        self.assertEqual(confirm.status_code, 200)
        self.assertContains(confirm, 'id="btn-confirm-delete"')

        deleted = self.client.post(reverse('item_delete', args=[self.item.pk]), follow=True)
        self.assertRedirects(deleted, reverse('item_list'))
        self.assertFalse(LostFoundItem.objects.filter(pk=self.item.pk).exists())

    def test_claim_submission_and_approval_marks_item_returned(self):
        # Other student submits claim
        self.client.force_login(self.other_student)
        claim_resp = self.client.post(
            reverse('item_detail', args=[self.item.pk]),
            {'proof_description': 'It has a blue university crest sticker on the back of the case.'},
            follow=True,
        )
        self.assertRedirects(claim_resp, reverse('item_detail', args=[self.item.pk]))
        claim = ClaimRequest.objects.get(item=self.item, claimant=self.other_student)
        self.assertTrue(claim.claim_code.startswith('CLM-'))
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, LostFoundItem.STATUS_PENDING)

        # Claimant cannot self-approve
        unauth = self.client.post(
            reverse('claim_update_status', args=[claim.pk]),
            {'status': 'APPROVED'},
            follow=True,
        )
        self.assertContains(unauth, 'You do not have permission to update this claim.')
        claim.refresh_from_db()
        self.assertEqual(claim.status, ClaimRequest.STATUS_PENDING)

        # Staff approves -> parent item becomes RETURNED and Claim Pass QR renders
        self.client.force_login(self.admin)
        approve = self.client.post(
            reverse('claim_update_status', args=[claim.pk]),
            {'status': 'APPROVED'},
            follow=True,
        )
        self.assertRedirects(approve, reverse('item_detail', args=[self.item.pk]))
        claim.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(claim.status, ClaimRequest.STATUS_APPROVED)
        self.assertEqual(self.item.status, LostFoundItem.STATUS_RETURNED)
        self.assertContains(approve, 'id="claim-qrcode"')
        self.assertContains(approve, claim.claim_code)

    def test_claim_rejection_reverts_item_to_unclaimed(self):
        claim = ClaimRequest.objects.create(
            item=self.item,
            claimant=self.other_student,
            proof_description='I think this might be my white earbuds case.',
        )
        self.item.status = LostFoundItem.STATUS_PENDING
        self.item.save()

        # Non-admin item reporter cannot approve or reject claims
        self.client.force_login(self.owner)
        detail = self.client.get(reverse('item_detail', args=[self.item.pk]))
        self.assertNotContains(detail, f'id="btn-approve-claim-{claim.pk}"')
        self.assertNotContains(detail, f'id="btn-reject-claim-{claim.pk}"')

        blocked = self.client.post(
            reverse('claim_update_status', args=[claim.pk]),
            {'status': 'REJECTED'},
            follow=True,
        )
        self.assertContains(blocked, 'You do not have permission to update this claim.')
        claim.refresh_from_db()
        self.assertEqual(claim.status, ClaimRequest.STATUS_PENDING)

        # Only admin can reject claims
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('claim_update_status', args=[claim.pk]),
            {'status': 'REJECTED'},
            follow=True,
        )
        self.assertRedirects(resp, reverse('item_detail', args=[self.item.pk]))
        claim.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(claim.status, ClaimRequest.STATUS_REJECTED)
        self.assertEqual(self.item.status, LostFoundItem.STATUS_UNCLAIMED)


class RestApiTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin',
            password='admin123',
            is_staff=True,
            is_superuser=True,
        )
        self.owner = User.objects.create_user(
            username='student1',
            password='student123',
        )
        self.other = User.objects.create_user(
            username='student2',
            password='student123',
        )
        self.category = Category.objects.create(name='Electronics')
        self.item = LostFoundItem.objects.create(
            title='Silver Power Bank',
            category=self.category,
            report_type=LostFoundItem.REPORT_TYPE_FOUND,
            status=LostFoundItem.STATUS_UNCLAIMED,
            location='UA Library',
            date_reported=timezone.localdate(),
            description='Found near the charging station on the ground floor.',
            verification_hint='State the brand and sticker on the back.',
            reported_by=self.owner,
        )

    def _basic_auth_header(self, username, password):
        token = base64.b64encode(f'{username}:{password}'.encode('utf-8')).decode('ascii')
        return f'Basic {token}'

    def test_api_items_get_and_filters(self):
        LostFoundItem.objects.create(
            title='Blue Umbrella',
            category=self.category,
            report_type=LostFoundItem.REPORT_TYPE_LOST,
            status=LostFoundItem.STATUS_RETURNED,
            location='Main Canteen',
            date_reported=timezone.localdate(),
            description='Left beside the entrance table.',
            verification_hint='Handle color',
            reported_by=self.admin,
        )

        resp = self.client.get(reverse('api_items'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['count'], 2)
        self.assertEqual(len(data['items']), 2)

        q_resp = self.client.get(reverse('api_items'), {'q': 'Power Bank', 'status': 'UNCLAIMED'})
        self.assertEqual(q_resp.status_code, 200)
        q_data = q_resp.json()
        self.assertEqual(q_data['count'], 1)
        self.assertEqual(q_data['items'][0]['tracking_code'], self.item.tracking_code)

    def test_api_items_post_unauthenticated_returns_401(self):
        resp = self.client.post(
            reverse('api_items'),
            data=json.dumps({'title': 'Test'}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 401)

    def test_api_items_post_basic_auth_validation_and_201(self):
        headers = {'HTTP_AUTHORIZATION': self._basic_auth_header('student1', 'student123')}

        # Missing required fields -> 400
        bad_resp = self.client.post(
            reverse('api_items'),
            data=json.dumps({'title': 'Incomplete Item'}),
            content_type='application/json',
            **headers,
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertIn('errors', bad_resp.json())

        # Valid payload -> 201
        valid_payload = {
            'title': 'Black Calculator',
            'category_id': self.category.pk,
            'report_type': 'FOUND',
            'location': 'Building A',
            'date_reported': timezone.localdate().isoformat(),
            'description': 'Found on desk in Room A-102.',
        }
        ok_resp = self.client.post(
            reverse('api_items'),
            data=json.dumps(valid_payload),
            content_type='application/json',
            **headers,
        )
        self.assertEqual(ok_resp.status_code, 201)
        body = ok_resp.json()
        self.assertEqual(body['title'], 'Black Calculator')
        self.assertEqual(body['reported_by'], 'student1')
        self.assertTrue(body['tracking_code'].startswith('UA-LF-'))

    def test_api_item_detail_get_404_and_200(self):
        missing = self.client.get(reverse('api_item_detail', args=[99999]))
        self.assertEqual(missing.status_code, 404)

        ok = self.client.get(reverse('api_item_detail', args=[self.item.pk]))
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()['tracking_code'], self.item.tracking_code)

    def test_api_item_detail_patch_auth_and_update(self):
        # Unauthenticated -> 401
        unauth = self.client.patch(
            reverse('api_item_detail', args=[self.item.pk]),
            data=json.dumps({'status': 'RETURNED'}),
            content_type='application/json',
        )
        self.assertEqual(unauth.status_code, 401)

        # Invalid status -> 400
        self.client.force_login(self.owner)
        bad = self.client.patch(
            reverse('api_item_detail', args=[self.item.pk]),
            data=json.dumps({'status': 'INVALID_STATUS'}),
            content_type='application/json',
        )
        self.assertEqual(bad.status_code, 400)

        # Valid PATCH -> 200
        ok = self.client.patch(
            reverse('api_item_detail', args=[self.item.pk]),
            data=json.dumps({'status': 'RETURNED'}),
            content_type='application/json',
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()['status'], 'RETURNED')
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, LostFoundItem.STATUS_RETURNED)

    def test_api_item_detail_delete_auth_401_403_200(self):
        # Unauthenticated -> 401
        r401 = self.client.delete(reverse('api_item_detail', args=[self.item.pk]))
        self.assertEqual(r401.status_code, 401)

        # Forbidden user -> 403
        r403 = self.client.delete(
            reverse('api_item_detail', args=[self.item.pk]),
            HTTP_AUTHORIZATION=self._basic_auth_header('student2', 'student123'),
        )
        self.assertEqual(r403.status_code, 403)
        self.assertTrue(LostFoundItem.objects.filter(pk=self.item.pk).exists())

        # Staff user -> 200
        r200 = self.client.delete(
            reverse('api_item_detail', args=[self.item.pk]),
            HTTP_AUTHORIZATION=self._basic_auth_header('admin', 'admin123'),
        )
        self.assertEqual(r200.status_code, 200)
        self.assertEqual(r200.json(), {'message': 'Item deleted'})
        self.assertFalse(LostFoundItem.objects.filter(pk=self.item.pk).exists())

    def test_item_list_template_includes_fetch_api_and_mark_returned(self):
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('item_list'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('/api/items/', html)
        self.assertIn('X-CSRFToken', html)
        self.assertIn('btn-mark-returned', html)
        self.assertIn('Mark Returned', html)


class AdminPanelTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin',
            password='admin123',
            email='admin@ua.edu.ph',
            is_staff=True,
            is_superuser=True,
        )
        self.student = User.objects.create_user(
            username='student1',
            password='student123',
            email='student1@ua.edu.ph',
        )
        self.electronics = Category.objects.create(
            name='Electronics',
            description='Devices and accessories',
        )
        self.empty_category = Category.objects.create(
            name='Temporary Category',
            description='Unused category',
        )
        self.item = LostFoundItem.objects.create(
            title='Black Mechanical Keyboard',
            category=self.electronics,
            report_type=LostFoundItem.REPORT_TYPE_FOUND,
            status=LostFoundItem.STATUS_PENDING,
            location='Building A',
            date_reported=timezone.localdate(),
            description='Found in Computer Lab 1 after class.',
            verification_hint='Describe the keycap color on the Esc key.',
            reported_by=self.admin,
        )
        self.claim = ClaimRequest.objects.create(
            item=self.item,
            claimant=self.student,
            proof_description='It has a red Esc keycap and a braided USB-C cable.',
        )

    def test_admin_panel_requires_login_and_staff(self):
        unauth = self.client.get(reverse('admin_panel'))
        self.assertEqual(unauth.status_code, 302)
        self.assertIn('/login/', unauth['Location'])

        self.client.force_login(self.student)
        dash = self.client.get(reverse('dashboard'))
        self.assertNotContains(dash, 'id="nav-admin-panel"')

        blocked = self.client.get(reverse('admin_panel'), follow=True)
        self.assertRedirects(blocked, reverse('dashboard'))
        self.assertContains(blocked, 'Admin access is required')

        blocked_post = self.client.post(
            reverse('admin_category_create'),
            {'name': 'Unauthorized Cat'},
            follow=True,
        )
        self.assertRedirects(blocked_post, reverse('dashboard'))
        self.assertFalse(Category.objects.filter(name='Unauthorized Cat').exists())

    def test_staff_sees_admin_panel_and_tabs(self):
        self.client.force_login(self.admin)
        dash = self.client.get(reverse('dashboard'))
        self.assertContains(dash, 'id="nav-admin-panel"')
        self.assertContains(dash, 'id="btn-open-admin-panel"')

        for tab, expected in [
            ('claims', self.claim.claim_code),
            ('items', self.item.tracking_code),
            ('categories', self.electronics.name),
            ('users', self.student.username),
        ]:
            resp = self.client.get(reverse('admin_panel'), {'tab': tab})
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, expected)

    def test_admin_can_approve_claim_and_redirect_back_to_admin_panel(self):
        self.client.force_login(self.admin)
        next_url = f"{reverse('admin_panel')}?tab=claims"
        resp = self.client.post(
            reverse('claim_update_status', args=[self.claim.pk]),
            {'status': 'APPROVED', 'next': next_url},
            follow=True,
        )
        self.assertRedirects(resp, next_url)
        self.claim.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(self.claim.status, ClaimRequest.STATUS_APPROVED)
        self.assertEqual(self.item.status, LostFoundItem.STATUS_RETURNED)

    def test_admin_item_status_update(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('admin_item_status', args=[self.item.pk]),
            {'status': LostFoundItem.STATUS_UNCLAIMED},
            follow=True,
        )
        self.assertRedirects(resp, f"{reverse('admin_panel')}?tab=items")
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, LostFoundItem.STATUS_UNCLAIMED)

    def test_admin_category_create_and_safe_delete(self):
        self.client.force_login(self.admin)

        create_resp = self.client.post(
            reverse('admin_category_create'),
            {'name': 'Keys & Lanyards', 'description': 'Dorm and locker keys.'},
            follow=True,
        )
        self.assertRedirects(create_resp, f"{reverse('admin_panel')}?tab=categories")
        self.assertTrue(Category.objects.filter(name='Keys & Lanyards').exists())

        # Non-empty category cannot be deleted
        blocked_del = self.client.post(
            reverse('admin_category_delete', args=[self.electronics.pk]),
            follow=True,
        )
        self.assertContains(blocked_del, 'Cannot delete')
        self.assertTrue(Category.objects.filter(pk=self.electronics.pk).exists())

        # Empty category can be deleted
        ok_del = self.client.post(
            reverse('admin_category_delete', args=[self.empty_category.pk]),
            follow=True,
        )
        self.assertContains(ok_del, 'deleted')
        self.assertFalse(Category.objects.filter(pk=self.empty_category.pk).exists())

    def test_admin_user_role_and_active_toggles(self):
        self.client.force_login(self.admin)

        # Toggle student1 -> staff
        staff_resp = self.client.post(
            reverse('admin_user_toggle_staff', args=[self.student.pk]),
            follow=True,
        )
        self.assertRedirects(staff_resp, f"{reverse('admin_panel')}?tab=users")
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_staff)

        # Toggle student1 -> inactive
        active_resp = self.client.post(
            reverse('admin_user_toggle_active', args=[self.student.pk]),
            follow=True,
        )
        self.assertRedirects(active_resp, f"{reverse('admin_panel')}?tab=users")
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)

        # Self-demotion & self-deactivation blocked
        self_staff = self.client.post(
            reverse('admin_user_toggle_staff', args=[self.admin.pk]),
            follow=True,
        )
        self.assertContains(self_staff, 'cannot change your own staff status')
        self_active = self.client.post(
            reverse('admin_user_toggle_active', args=[self.admin.pk]),
            follow=True,
        )
        self.assertContains(self_active, 'cannot deactivate your own account')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_staff)
        self.assertTrue(self.admin.is_active)

    def test_password_change_flow(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('password_change'),
            {
                'old_password': 'admin123',
                'new_password1': 'NewAdminPass2026!',
                'new_password2': 'NewAdminPass2026!',
            },
            follow=True,
        )
        self.assertRedirects(resp, reverse('admin_panel'))
        self.assertContains(resp, 'Your password has been updated successfully.')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('NewAdminPass2026!'))

    @override_settings(SESSION_IDLE_TIMEOUT=60)
    def test_inactivity_session_timeout(self):
        self.client.force_login(self.admin)
        session = self.client.session
        session['last_activity'] = int(time.time()) - 120
        session.save()

        resp = self.client.get(reverse('admin_panel'), follow=True)
        self.assertRedirects(resp, f"{reverse('login')}?next={reverse('admin_panel')}")
        self.assertContains(resp, 'expired due to inactivity')

    def test_receiving_releasing_and_public_showcase(self):
        # Receive a new item as admin
        self.client.force_login(self.admin)
        rx_resp = self.client.post(
            reverse('admin_receive_item'),
            {
                'title': 'Silver Laptop Stand',
                'category': self.electronics.pk,
                'report_type': LostFoundItem.REPORT_TYPE_FOUND,
                'location': 'UA Library 3F',
                'date_reported': timezone.localdate().isoformat(),
                'turned_in_by': 'Guard Reyes',
                'storage_location': 'OSA Vault Shelf A-2',
                'received_at': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
                'received_by': self.admin.pk,
                'description': 'Foldable aluminum stand found near study cubicles.',
                'verification_hint': 'State the sticker brand on the underside.',
            },
            follow=True,
        )
        received_item = LostFoundItem.objects.get(title='Silver Laptop Stand')
        self.assertRedirects(rx_resp, reverse('item_detail', args=[received_item.pk]))
        self.assertEqual(received_item.storage_location, 'OSA Vault Shelf A-2')
        self.assertEqual(received_item.turned_in_by, 'Guard Reyes')
        self.assertTrue(
            ItemActionLog.objects.filter(
                item=received_item,
                action=ItemActionLog.ACTION_RECEIVED,
            ).exists()
        )

        # Anonymous user can browse Public Showcase and see public info ONLY
        self.client.logout()
        showcase = self.client.get(reverse('public_showcase'))
        self.assertEqual(showcase.status_code, 200)
        self.assertContains(showcase, 'Silver Laptop Stand')
        self.assertNotContains(showcase, 'OSA Vault Shelf A-2')
        self.assertNotContains(showcase, 'Guard Reyes')

        pub_detail = self.client.get(reverse('public_item_detail', args=[received_item.pk]))
        self.assertEqual(pub_detail.status_code, 200)
        self.assertContains(pub_detail, 'Silver Laptop Stand')
        self.assertNotContains(pub_detail, 'State the sticker brand on the underside.')
        self.assertNotContains(pub_detail, 'OSA Vault Shelf A-2')

        # Release the item as admin -> automatically removed from public showcase
        self.client.force_login(self.admin)
        rel_resp = self.client.post(
            reverse('admin_release_item', args=[received_item.pk]),
            {
                'released_to_name': 'Maria Clara',
                'released_to_id': 'UA-2024-00881',
                'released_at': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
                'released_by': self.admin.pk,
                'verification_notes': 'Matched underside sticker and serial.',
            },
            follow=True,
        )
        self.assertRedirects(rel_resp, reverse('item_detail', args=[received_item.pk]))
        received_item.refresh_from_db()
        self.assertEqual(received_item.status, LostFoundItem.STATUS_RETURNED)
        self.assertEqual(received_item.released_to_name, 'Maria Clara')
        self.assertEqual(received_item.released_to_id, 'UA-2024-00881')
        self.assertTrue(
            ItemActionLog.objects.filter(
                item=received_item,
                action=ItemActionLog.ACTION_RELEASED,
            ).exists()
        )

        # Public showcase no longer lists the released item
        self.client.logout()
        showcase_after = self.client.get(reverse('public_showcase'))
        self.assertNotContains(showcase_after, 'Silver Laptop Stand')
        pub_detail_after = self.client.get(reverse('public_item_detail', args=[received_item.pk]))
        self.assertEqual(pub_detail_after.status_code, 404)

    def test_action_history_records_updates_and_deletions(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse('item_update', args=[self.item.pk]),
            {
                'title': 'Black Mechanical Keyboard v2',
                'category': self.electronics.pk,
                'report_type': LostFoundItem.REPORT_TYPE_FOUND,
                'status': LostFoundItem.STATUS_PENDING,
                'location': 'Building A Lab 2',
                'date_reported': timezone.localdate().isoformat(),
                'description': 'Found in Computer Lab 1 after class.',
                'verification_hint': 'Describe the keycap color on the Esc key.',
            },
        )
        update_log = ItemActionLog.objects.filter(
            item=self.item,
            action=ItemActionLog.ACTION_UPDATED,
        ).first()
        self.assertIsNotNone(update_log)
        self.assertEqual(update_log.old_data['title'], 'Black Mechanical Keyboard')
        self.assertEqual(update_log.new_data['title'], 'Black Mechanical Keyboard v2')

        # Delete item -> log survives with tracking code and old snapshot
        tracking_code = self.item.tracking_code
        self.client.post(reverse('item_delete', args=[self.item.pk]))
        delete_log = ItemActionLog.objects.filter(
            item_tracking_code=tracking_code,
            action=ItemActionLog.ACTION_DELETED,
        ).first()
        self.assertIsNotNone(delete_log)
        self.assertEqual(delete_log.actor_username, 'admin')
        self.assertEqual(delete_log.old_data['title'], 'Black Mechanical Keyboard v2')

        history_page = self.client.get(reverse('admin_panel'), {'tab': 'history'})
        self.assertEqual(history_page.status_code, 200)
        self.assertContains(history_page, tracking_code)

    def test_clerk_rbac_permissions_and_admin_set_role(self):
        clerk = User.objects.create_user(
            username='clerk1',
            password='clerk123',
            is_staff=True,
        )
        set_user_role(clerk, UserProfile.ROLE_CLERK)

        # Clerk can access operational tabs & receive existing item
        self.client.force_login(clerk)
        for tab in ['overview', 'claims', 'items']:
            resp = self.client.get(reverse('admin_panel'), {'tab': tab})
            self.assertEqual(resp.status_code, 200)

        # Clerk is blocked from administrator-only tabs and actions
        for restricted_tab in ['history', 'categories', 'users']:
            resp = self.client.get(reverse('admin_panel'), {'tab': restricted_tab}, follow=True)
            self.assertRedirects(resp, f"{reverse('admin_panel')}?tab=overview")
            self.assertContains(resp, 'Administrator permission is required')

        cat_block = self.client.post(
            reverse('admin_category_create'),
            {'name': 'Clerk Blocked Category'},
            follow=True,
        )
        self.assertRedirects(cat_block, reverse('admin_panel'))
        self.assertFalse(Category.objects.filter(name='Clerk Blocked Category').exists())

        del_block = self.client.post(reverse('item_delete', args=[self.item.pk]), follow=True)
        self.assertRedirects(del_block, reverse('item_detail', args=[self.item.pk]))
        self.assertContains(del_block, 'Only an Administrator can permanently delete')
        self.assertTrue(LostFoundItem.objects.filter(pk=self.item.pk).exists())

        # Clerk CAN record custody for an existing reported item
        rx_existing = self.client.post(
            reverse('admin_receive_existing_item', args=[self.item.pk]),
            {
                'turned_in_by': 'Guard Cruz',
                'storage_location': 'Desk Shelf C-1',
                'received_at': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
                'received_by': clerk.pk,
            },
            follow=True,
        )
        self.assertRedirects(rx_existing, reverse('item_detail', args=[self.item.pk]))
        self.item.refresh_from_db()
        self.assertEqual(self.item.storage_location, 'Desk Shelf C-1')
        self.assertEqual(self.item.turned_in_by, 'Guard Cruz')
        self.assertEqual(self.item.received_by, clerk)
        self.assertTrue(
            ItemActionLog.objects.filter(
                item=self.item,
                action=ItemActionLog.ACTION_RECEIVED,
            ).exists()
        )

        # Administrator can explicitly assign Clerk -> Administrator -> Student
        self.client.force_login(self.admin)
        promote = self.client.post(
            reverse('admin_user_set_role', args=[clerk.pk]),
            {'role': UserProfile.ROLE_ADMINISTRATOR},
            follow=True,
        )
        self.assertRedirects(promote, f"{reverse('admin_panel')}?tab=users")
        clerk.refresh_from_db()
        self.assertEqual(clerk.portal_profile.role, UserProfile.ROLE_ADMINISTRATOR)
        self.assertTrue(clerk.is_staff)

        demote = self.client.post(
            reverse('admin_user_set_role', args=[clerk.pk]),
            {'role': UserProfile.ROLE_STUDENT},
            follow=True,
        )
        self.assertRedirects(demote, f"{reverse('admin_panel')}?tab=users")
        clerk.refresh_from_db()
        self.assertEqual(clerk.portal_profile.role, UserProfile.ROLE_STUDENT)
        self.assertFalse(clerk.is_staff)

    def test_approving_claim_closes_other_pending_claims(self):
        other_user = User.objects.create_user(username='student2', password='student123')
        second_claim = ClaimRequest.objects.create(
            item=self.item,
            claimant=other_user,
            proof_description='Trying to claim the same keyboard as student2.',
        )
        self.client.force_login(self.admin)
        self.client.post(
            reverse('claim_update_status', args=[self.claim.pk]),
            {'status': 'APPROVED', 'verification_notes': 'Verified serial and keycap.'},
        )
        self.claim.refresh_from_db()
        second_claim.refresh_from_db()
        self.assertEqual(self.claim.status, ClaimRequest.STATUS_APPROVED)
        self.assertEqual(second_claim.status, ClaimRequest.STATUS_REJECTED)
        self.assertEqual(second_claim.verification_notes, 'Item released to verified owner.')

    def test_api_patch_permission_audit_log_and_hint_privacy(self):
        # Unauthenticated GET should NOT leak verification_hint
        anon_get = self.client.get(reverse('api_item_detail', args=[self.item.pk]))
        self.assertEqual(anon_get.status_code, 200)
        self.assertNotIn('verification_hint', anon_get.json())

        # Unrelated student gets 403 on PATCH
        self.client.force_login(self.student)
        forbidden_patch = self.client.patch(
            reverse('api_item_detail', args=[self.item.pk]),
            data=json.dumps({'status': 'RETURNED'}),
            content_type='application/json',
        )
        self.assertEqual(forbidden_patch.status_code, 403)

        # Staff PATCH logs accurate old_data and new_data in ItemActionLog
        self.client.force_login(self.admin)
        ok_patch = self.client.patch(
            reverse('api_item_detail', args=[self.item.pk]),
            data=json.dumps({'status': 'RETURNED'}),
            content_type='application/json',
        )
        self.assertEqual(ok_patch.status_code, 200)
        log = ItemActionLog.objects.filter(
            item=self.item,
            action=ItemActionLog.ACTION_STATUS_CHANGED,
        ).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.old_data.get('status'), LostFoundItem.STATUS_PENDING)
        self.assertEqual(log.new_data.get('status'), LostFoundItem.STATUS_RETURNED)
