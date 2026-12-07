from django.contrib import admin

from .models import Category, ClaimRequest, ItemActionLog, LostFoundItem, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role')
    list_filter = ('role',)
    search_fields = ('user__username', 'user__email')


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')
    search_fields = ('name',)


@admin.register(LostFoundItem)
class LostFoundItemAdmin(admin.ModelAdmin):
    list_display = (
        'tracking_code',
        'title',
        'category',
        'report_type',
        'status',
        'location',
        'date_reported',
        'reported_by',
    )
    list_filter = ('report_type', 'status', 'category', 'date_reported')
    search_fields = ('tracking_code', 'title', 'location', 'description')
    readonly_fields = ('tracking_code', 'created_at', 'updated_at')


@admin.register(ClaimRequest)
class ClaimRequestAdmin(admin.ModelAdmin):
    list_display = ('claim_code', 'item', 'claimant', 'status', 'reviewed_by', 'submitted_at')
    list_filter = ('status', 'submitted_at')
    search_fields = ('claim_code', 'item__tracking_code', 'item__title', 'claimant__username')
    readonly_fields = ('claim_code', 'submitted_at', 'reviewed_at')


@admin.register(ItemActionLog)
class ItemActionLogAdmin(admin.ModelAdmin):
    list_display = ('item_tracking_code', 'action', 'actor_username', 'created_at')
    list_filter = ('action', 'created_at')
    search_fields = ('item_tracking_code', 'item_title', 'actor_username', 'summary')
    readonly_fields = ('created_at',)
