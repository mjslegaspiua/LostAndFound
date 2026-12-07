import os
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.crypto import get_random_string

from portal.models import Category, LostFoundItem, UserProfile, set_user_role


class Command(BaseCommand):
    help = 'Seeds initial users, categories, and sample Lost & Found items for UA AssumptionFind.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--admin-password',
            dest='admin_password',
            default=os.environ.get('SEED_ADMIN_PASSWORD', ''),
            help='Password for the seeded administrator account (or set SEED_ADMIN_PASSWORD).',
        )
        parser.add_argument(
            '--clerk-password',
            dest='clerk_password',
            default=os.environ.get('SEED_CLERK_PASSWORD', ''),
            help='Password for the seeded clerk account (or set SEED_CLERK_PASSWORD).',
        )
        parser.add_argument(
            '--student-password',
            dest='student_password',
            default=os.environ.get('SEED_STUDENT_PASSWORD', ''),
            help='Password for the seeded student account (or set SEED_STUDENT_PASSWORD).',
        )

    def _ensure_user(self, *, username, email, first_name, last_name, role, is_superuser, explicit_password):
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                'email': email,
                'first_name': first_name,
                'last_name': last_name,
                'is_staff': role in (UserProfile.ROLE_ADMINISTRATOR, UserProfile.ROLE_CLERK),
                'is_superuser': is_superuser,
            },
        )
        if is_superuser and not user.is_superuser:
            user.is_superuser = True
            user.is_staff = True
            user.save(update_fields=['is_superuser', 'is_staff'])

        generated_password = None
        if explicit_password:
            user.set_password(explicit_password)
            user.save(update_fields=['password'])
        elif created:
            generated_password = get_random_string(12)
            user.set_password(generated_password)
            user.save(update_fields=['password'])

        set_user_role(user, role)
        status_label = 'Created' if created else 'Verified'
        msg = f'{status_label} {role.lower()} user: {username}'
        if generated_password:
            msg += f' (generated initial password: {generated_password})'
        self.stdout.write(self.style.SUCCESS(msg))
        return user

    def handle(self, *args, **options):
        admin_user = self._ensure_user(
            username='admin',
            email='admin@ua.edu.ph',
            first_name='UA',
            last_name='Administrator',
            role=UserProfile.ROLE_ADMINISTRATOR,
            is_superuser=True,
            explicit_password=options.get('admin_password', '').strip(),
        )
        self._ensure_user(
            username='clerk1',
            email='clerk1@ua.edu.ph',
            first_name='Desk',
            last_name='Clerk',
            role=UserProfile.ROLE_CLERK,
            is_superuser=False,
            explicit_password=options.get('clerk_password', '').strip(),
        )
        student_user = self._ensure_user(
            username='student1',
            email='student1@ua.edu.ph',
            first_name='Juan',
            last_name='Dela Cruz',
            role=UserProfile.ROLE_STUDENT,
            is_superuser=False,
            explicit_password=options.get('student_password', '').strip(),
        )

        # 2. Seed Categories
        categories_data = [
            (
                'Electronics',
                'Smartphones, earphones, calculators, power banks, laptops, and chargers.',
            ),
            (
                'ID & Cards',
                'University IDs, library cards, ATM cards, and government-issued IDs.',
            ),
            (
                'Bags & Wallets',
                'Backpacks, tote bags, pouches, coin purses, and wallets.',
            ),
            (
                'Tumblers & Accessories',
                'Insulated tumblers, umbrellas, eyeglasses, watches, and jewelry.',
            ),
            (
                'Books & School Supplies',
                'Textbooks, notebooks, lab manuals, pencil cases, and drafting tools.',
            ),
        ]

        categories = {}
        for name, description in categories_data:
            category, created = Category.objects.get_or_create(
                name=name,
                defaults={'description': description},
            )
            categories[name] = category
            if created:
                self.stdout.write(self.style.SUCCESS(f'Created category: {name}'))

        # 3. Seed 6 Sample Lost & Found Items
        today = timezone.localdate()
        sample_items = [
            {
                'title': 'Wireless Earbuds in White Charging Case',
                'category': categories['Electronics'],
                'report_type': LostFoundItem.REPORT_TYPE_FOUND,
                'status': LostFoundItem.STATUS_UNCLAIMED,
                'location': 'UA Library',
                'date_reported': today - timedelta(days=5),
                'description': 'Found left on a study table near the 2nd floor reference section of the UA Library.',
                'verification_hint': 'Describe the protective silicone case color or engraving on the lid.',
                'reported_by': admin_user,
            },
            {
                'title': 'UA Student ID with Blue Lanyard',
                'category': categories['ID & Cards'],
                'report_type': LostFoundItem.REPORT_TYPE_FOUND,
                'status': LostFoundItem.STATUS_UNCLAIMED,
                'location': 'Gate 1 Guardhouse',
                'date_reported': today - timedelta(days=4),
                'description': 'Turned over to the duty security guard at Gate 1 Guardhouse during morning dismissal.',
                'verification_hint': 'Provide the full student number and academic program printed on the ID.',
                'reported_by': admin_user,
            },
            {
                'title': 'Black Leather Bifold Wallet',
                'category': categories['Bags & Wallets'],
                'report_type': LostFoundItem.REPORT_TYPE_LOST,
                'status': LostFoundItem.STATUS_UNCLAIMED,
                'location': 'Main Canteen',
                'date_reported': today - timedelta(days=3),
                'description': 'Misplaced near the lunch counter seating area at the Main Canteen around 12:30 PM.',
                'verification_hint': 'Name two specific cards or keepsakes kept inside the wallet.',
                'reported_by': student_user,
            },
            {
                'title': 'Navy Blue 32oz Insulated Tumbler',
                'category': categories['Tumblers & Accessories'],
                'report_type': LostFoundItem.REPORT_TYPE_FOUND,
                'status': LostFoundItem.STATUS_PENDING,
                'location': 'Building A',
                'date_reported': today - timedelta(days=2),
                'description': 'Found beside the front row seats in Room A-204, Building A after an afternoon lecture.',
                'verification_hint': 'Identify the brand and stickers placed near the base of the tumbler.',
                'reported_by': admin_user,
            },
            {
                'title': 'Scientific Calculator and Spiral Notebook',
                'category': categories['Books & School Supplies'],
                'report_type': LostFoundItem.REPORT_TYPE_FOUND,
                'status': LostFoundItem.STATUS_UNCLAIMED,
                'location': 'Archdiocesan Chapel',
                'date_reported': today - timedelta(days=1),
                'description': 'Found on the left-side pew (row 4) inside the Archdiocesan Chapel after the noon Mass.',
                'verification_hint': 'State the calculator model and the initials written inside the cover.',
                'reported_by': admin_user,
            },
            {
                'title': 'Dark Blue Canvas Backpack',
                'category': categories['Bags & Wallets'],
                'report_type': LostFoundItem.REPORT_TYPE_LOST,
                'status': LostFoundItem.STATUS_UNCLAIMED,
                'location': 'UA Library',
                'date_reported': today,
                'description': 'Left briefly near the bag deposit counter at the UA Library entrance.',
                'verification_hint': 'Describe the keychain attached to the front zipper pocket and books inside.',
                'reported_by': student_user,
            },
        ]

        created_items_count = 0
        for item_data in sample_items:
            _, created = LostFoundItem.objects.get_or_create(
                title=item_data['title'],
                location=item_data['location'],
                defaults=item_data,
            )
            if created:
                created_items_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Seeding complete! Categories: {Category.objects.count()}, '
                f'Items created this run: {created_items_count} (Total items: {LostFoundItem.objects.count()}).'
            )
        )
