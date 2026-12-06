from django.contrib.auth.models import User
from django.db import models


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['name']

    def __str__(self):
        return self.name


class LostFoundItem(models.Model):
    REPORT_TYPE_FOUND = 'FOUND'
    REPORT_TYPE_LOST = 'LOST'
    REPORT_TYPE_CHOICES = [
        (REPORT_TYPE_FOUND, 'Found Item'),
        (REPORT_TYPE_LOST, 'Lost Item'),
    ]

    STATUS_UNCLAIMED = 'UNCLAIMED'
    STATUS_PENDING = 'PENDING'
    STATUS_RETURNED = 'RETURNED'
    STATUS_CHOICES = [
        (STATUS_UNCLAIMED, 'Unclaimed'),
        (STATUS_PENDING, 'Claim Pending'),
        (STATUS_RETURNED, 'Returned'),
    ]

    tracking_code = models.CharField(max_length=20, unique=True, blank=True)
    title = models.CharField(max_length=150)
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name='items',
    )
    report_type = models.CharField(max_length=10, choices=REPORT_TYPE_CHOICES)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_UNCLAIMED,
    )
    location = models.CharField(max_length=150)
    date_reported = models.DateField()
    description = models.TextField()
    verification_hint = models.CharField(max_length=255)
    image = models.ImageField(upload_to='items/', blank=True, null=True)
    reported_by = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='reported_items',
    )
    # Receiving fields (4.1)
    received_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='received_items',
    )
    turned_in_by = models.CharField(max_length=150, blank=True)
    storage_location = models.CharField(max_length=150, blank=True)
    # Releasing fields (4.2)
    released_at = models.DateTimeField(null=True, blank=True)
    released_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='released_items',
    )
    released_to_name = models.CharField(max_length=150, blank=True)
    released_to_id = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.tracking_code:
            existing_codes = LostFoundItem.objects.filter(
                tracking_code__startswith='UA-LF-'
            ).values_list('tracking_code', flat=True)
            max_num = 0
            for code in existing_codes:
                suffix = code.removeprefix('UA-LF-')
                if suffix.isdigit():
                    max_num = max(max_num, int(suffix))
            self.tracking_code = f'UA-LF-{max_num + 1:04d}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.tracking_code} - {self.title}'


class ClaimRequest(models.Model):
    STATUS_PENDING = 'PENDING'
    STATUS_APPROVED = 'APPROVED'
    STATUS_REJECTED = 'REJECTED'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Review'),
        (STATUS_APPROVED, 'Approved for Pickup'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    item = models.ForeignKey(
        LostFoundItem,
        on_delete=models.CASCADE,
        related_name='claims',
    )
    claimant = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='claims',
    )
    proof_description = models.TextField()
    proof_image = models.ImageField(upload_to='claim_proofs/', blank=True, null=True)
    claim_code = models.CharField(max_length=20, unique=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_claims',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    verification_notes = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-submitted_at']

    def save(self, *args, **kwargs):
        if not self.claim_code:
            existing_codes = ClaimRequest.objects.filter(
                claim_code__startswith='CLM-'
            ).values_list('claim_code', flat=True)
            max_num = 0
            for code in existing_codes:
                suffix = code.removeprefix('CLM-')
                if suffix.isdigit():
                    max_num = max(max_num, int(suffix))
            self.claim_code = f'CLM-{max_num + 1:04d}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.claim_code} - {self.item.title} ({self.claimant.username})'


class ItemActionLog(models.Model):
    ACTION_CREATED = 'CREATED'
    ACTION_UPDATED = 'UPDATED'
    ACTION_DELETED = 'DELETED'
    ACTION_STATUS_CHANGED = 'STATUS_CHANGED'
    ACTION_RECEIVED = 'RECEIVED'
    ACTION_RELEASED = 'RELEASED'
    ACTION_CLAIM_VERIFIED = 'CLAIM_VERIFIED'
    ACTION_CHOICES = [
        (ACTION_CREATED, 'Added Item'),
        (ACTION_UPDATED, 'Updated Item'),
        (ACTION_DELETED, 'Deleted Item'),
        (ACTION_STATUS_CHANGED, 'Changed Status'),
        (ACTION_RECEIVED, 'Received Item'),
        (ACTION_RELEASED, 'Released Item'),
        (ACTION_CLAIM_VERIFIED, 'Claim Verified'),
    ]

    item = models.ForeignKey(
        LostFoundItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='action_logs',
    )
    item_tracking_code = models.CharField(max_length=20)
    item_title = models.CharField(max_length=150)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='item_action_logs',
    )
    actor_username = models.CharField(max_length=150, blank=True)
    old_data = models.JSONField(default=dict, blank=True)
    new_data = models.JSONField(default=dict, blank=True)
    summary = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.item_tracking_code} - {self.get_action_display()} by {self.actor_username or "system"}'
