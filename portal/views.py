from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Case, Count, IntegerField, Q, When
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .audit import compute_item_diff, log_item_action, snapshot_item
from .forms import (
    CategoryForm,
    ClaimRequestForm,
    LoginForm,
    LostFoundItemForm,
    PortalPasswordChangeForm,
    ReceiveExistingItemForm,
    ReceiveItemForm,
    RegisterForm,
    ReleaseItemForm,
)
from .models import (
    Category,
    ClaimRequest,
    ItemActionLog,
    LostFoundItem,
    UserProfile,
    get_user_role,
    is_administrator,
    is_portal_staff,
    set_user_role,
)


def _safe_next_url(request, fallback_url):
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback_url


def staff_required(view_func):
    """Require an authenticated portal staff user (Administrator or Clerk)."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not is_portal_staff(request.user):
            messages.warning(request, 'Admin access is required to view that page.')
            return redirect('dashboard')
        return view_func(request, *args, **kwargs)

    return _wrapped


def admin_only(view_func):
    """Require an authenticated Administrator (higher tier than Clerk)."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not is_portal_staff(request.user):
            messages.warning(request, 'Admin access is required to view that page.')
            return redirect('dashboard')
        if not is_administrator(request.user):
            messages.warning(
                request,
                'Administrator permission is required to perform that action.',
            )
            return redirect('admin_panel')
        return view_func(request, *args, **kwargs)

    return _wrapped


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f'Welcome back, {user.username}!')
            return redirect(_safe_next_url(request, reverse('dashboard')))
        messages.error(request, 'Invalid username or password. Please try again.')
    else:
        form = LoginForm(request)

    return render(
        request,
        'portal/login.html',
        {'form': form, 'next': request.GET.get('next', '')},
    )


def register_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                f'Account created for "{user.username}". You may now sign in.',
            )
            return redirect('login')
        messages.error(request, 'Please correct the errors below to complete registration.')
    else:
        form = RegisterForm()

    return render(request, 'portal/register.html', {'form': form})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        logout(request)
        messages.success(request, 'You have been signed out.')
    return redirect('login')


@login_required
def password_change_view(request):
    if request.method == 'POST':
        form = PortalPasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Your password has been updated successfully.')
            return redirect('admin_panel' if is_portal_staff(user) else 'dashboard')
        messages.error(request, 'Please correct the password errors below.')
    else:
        form = PortalPasswordChangeForm(request.user)

    return render(request, 'portal/password_change.html', {'form': form})


def public_showcase(request):
    """Publicly accessible showcase showing only active (unreturned) items and public fields."""
    items = (
        LostFoundItem.objects.select_related('category')
        .exclude(status=LostFoundItem.STATUS_RETURNED)
        .order_by('-date_reported', '-created_at')
    )

    query = (request.GET.get('q') or '').strip()
    selected_category = (request.GET.get('category') or '').strip()
    selected_report_type = (request.GET.get('report_type') or '').strip()
    selected_status = (request.GET.get('status') or '').strip()

    if query:
        items = items.filter(
            Q(title__icontains=query)
            | Q(tracking_code__icontains=query)
            | Q(location__icontains=query)
            | Q(description__icontains=query)
        )
    if selected_category.isdigit():
        items = items.filter(category_id=int(selected_category))
    else:
        selected_category = ''
    if selected_report_type in {LostFoundItem.REPORT_TYPE_FOUND, LostFoundItem.REPORT_TYPE_LOST}:
        items = items.filter(report_type=selected_report_type)
    else:
        selected_report_type = ''
    if selected_status in {LostFoundItem.STATUS_UNCLAIMED, LostFoundItem.STATUS_PENDING}:
        items = items.filter(status=selected_status)
    else:
        selected_status = ''

    public_status_choices = [
        (LostFoundItem.STATUS_UNCLAIMED, 'Unclaimed'),
        (LostFoundItem.STATUS_PENDING, 'Claim Pending'),
    ]

    return render(
        request,
        'portal/public_showcase.html',
        {
            'items': items,
            'categories': Category.objects.all(),
            'report_type_choices': LostFoundItem.REPORT_TYPE_CHOICES,
            'status_choices': public_status_choices,
            'query': query,
            'selected_category': selected_category,
            'selected_report_type': selected_report_type,
            'selected_status': selected_status,
            'has_filters': any(
                [query, selected_category, selected_report_type, selected_status]
            ),
        },
    )


def public_item_detail(request, pk):
    """Public item overview showing ONLY non-private fields; returned items are hidden."""
    item = get_object_or_404(LostFoundItem.objects.select_related('category'), pk=pk)
    if item.status == LostFoundItem.STATUS_RETURNED:
        raise Http404('This item has already been claimed/returned and removed from public listing.')

    return render(
        request,
        'portal/public_item_detail.html',
        {'item': item},
    )


@login_required
def dashboard(request):
    recent_limit = getattr(settings, 'DASHBOARD_RECENT_LIMIT', 8)
    context = {
        'total_items': LostFoundItem.objects.count(),
        'in_storage_items': (
            LostFoundItem.objects.exclude(status=LostFoundItem.STATUS_RETURNED)
            .filter(
                Q(report_type=LostFoundItem.REPORT_TYPE_FOUND)
                | ~Q(storage_location='')
            )
            .count()
        ),
        'unclaimed_items': LostFoundItem.objects.filter(
            status=LostFoundItem.STATUS_UNCLAIMED
        ).count(),
        'pending_claims': ClaimRequest.objects.filter(
            status=ClaimRequest.STATUS_PENDING
        ).count(),
        'returned_items': LostFoundItem.objects.filter(
            status=LostFoundItem.STATUS_RETURNED
        ).count(),
        'recent_items': LostFoundItem.objects.select_related('category', 'reported_by')[:recent_limit],
    }
    return render(request, 'portal/dashboard.html', context)


@login_required
def item_list(request):
    items = LostFoundItem.objects.select_related('category', 'reported_by').all()

    query = (request.GET.get('q') or '').strip()
    selected_category = request.GET.get('category', '').strip()
    selected_report_type = request.GET.get('report_type', '').strip()
    selected_status = request.GET.get('status', '').strip()

    if query:
        items = items.filter(
            Q(title__icontains=query)
            | Q(tracking_code__icontains=query)
            | Q(location__icontains=query)
            | Q(description__icontains=query)
        )
    if selected_category:
        items = items.filter(category_id=selected_category)
    if selected_report_type:
        items = items.filter(report_type=selected_report_type)
    if selected_status:
        items = items.filter(status=selected_status)

    context = {
        'items': items,
        'categories': Category.objects.all(),
        'report_type_choices': LostFoundItem.REPORT_TYPE_CHOICES,
        'status_choices': LostFoundItem.STATUS_CHOICES,
        'query': query,
        'selected_category': selected_category,
        'selected_report_type': selected_report_type,
        'selected_status': selected_status,
        'has_filters': any([query, selected_category, selected_report_type, selected_status]),
    }
    return render(request, 'portal/item_list.html', context)


@login_required
def item_create(request):
    if request.method == 'POST':
        form = LostFoundItemForm(request.POST, request.FILES)
        if form.is_valid():
            item = form.save(commit=False)
            item.reported_by = request.user
            item.save()
            log_item_action(
                action=ItemActionLog.ACTION_CREATED,
                item=item,
                actor=request.user,
                new_data=snapshot_item(item),
                summary=f'Reported {item.get_report_type_display().lower()} item.',
            )
            messages.success(
                request,
                f'Item "{item.title}" ({item.tracking_code}) has been reported successfully.',
            )
            return redirect('item_detail', pk=item.pk)
        messages.error(request, 'Please correct the errors below before submitting.')
    else:
        form = LostFoundItemForm()

    return render(
        request,
        'portal/item_form.html',
        {
            'form': form,
            'is_edit': False,
        },
    )


@login_required
def item_detail(request, pk):
    item = get_object_or_404(
        LostFoundItem.objects.select_related(
            'category', 'reported_by', 'received_by', 'released_by'
        ),
        pk=pk,
    )
    is_staff = is_portal_staff(request.user)
    is_admin = is_administrator(request.user)
    can_manage = is_staff or item.reported_by_id == request.user.id
    can_delete = is_admin or (not is_staff and item.reported_by_id == request.user.id)

    if request.method == 'POST':
        if item.status == LostFoundItem.STATUS_RETURNED:
            messages.warning(
                request,
                'This item has already been returned and is closed for new claims.',
            )
            return redirect('item_detail', pk=item.pk)

        if item.claims.filter(
            claimant=request.user,
            status=ClaimRequest.STATUS_PENDING,
        ).exists():
            messages.warning(
                request,
                'You already have a pending claim request for this item.',
            )
            return redirect('item_detail', pk=item.pk)

        claim_form = ClaimRequestForm(request.POST, request.FILES)
        if claim_form.is_valid():
            claim = claim_form.save(commit=False)
            claim.item = item
            claim.claimant = request.user
            claim.save()
            old_status = item.status
            if item.status == LostFoundItem.STATUS_UNCLAIMED:
                item.status = LostFoundItem.STATUS_PENDING
                item.save(update_fields=['status', 'updated_at'])
                log_item_action(
                    action=ItemActionLog.ACTION_STATUS_CHANGED,
                    item=item,
                    actor=request.user,
                    old_data={'status': old_status},
                    new_data={'status': item.status},
                    summary=f'Claim {claim.claim_code} submitted; item status set to Claim Pending.',
                )
            messages.success(
                request,
                f'Claim request {claim.claim_code} submitted and is now pending review.',
            )
            return redirect('item_detail', pk=item.pk)
        messages.error(request, 'Please provide valid ownership proof details.')
    else:
        claim_form = ClaimRequestForm()

    if is_staff:
        claims = item.claims.select_related('claimant', 'reviewed_by').all()
        approved_claim = claims.filter(status=ClaimRequest.STATUS_APPROVED).first()
    else:
        claims = item.claims.filter(claimant=request.user).select_related('claimant', 'reviewed_by')
        approved_claim = claims.filter(status=ClaimRequest.STATUS_APPROVED).first()

    has_pending_claim = item.claims.filter(
        claimant=request.user,
        status=ClaimRequest.STATUS_PENDING,
    ).exists()

    item_qr_payload = (
        f'{item.tracking_code} | {item.title} | {item.location} | '
        f'{request.build_absolute_uri(request.path)}'
    )

    log_limit = getattr(settings, 'ITEM_DETAIL_LOG_LIMIT', 20)
    action_logs = (
        item.action_logs.select_related('actor').all()[:log_limit]
        if is_staff
        else []
    )

    context = {
        'item': item,
        'can_manage': can_manage,
        'can_delete': can_delete,
        'claims': claims,
        'approved_claim': approved_claim,
        'claim_form': claim_form,
        'has_pending_claim': has_pending_claim,
        'item_qr_payload': item_qr_payload,
        'action_logs': action_logs,
    }
    return render(request, 'portal/item_detail.html', context)


@login_required
def item_update(request, pk):
    item = get_object_or_404(LostFoundItem, pk=pk)
    if not (is_portal_staff(request.user) or item.reported_by_id == request.user.id):
        messages.warning(request, 'You do not have permission to edit this item.')
        return redirect('item_detail', pk=item.pk)

    if request.method == 'POST':
        before = snapshot_item(item)
        previous_image_name = item.image.name if item.image else ''
        storage = item.image.storage if item.image else None
        form = LostFoundItemForm(request.POST, request.FILES, instance=item)
        if form.is_valid():
            updated_item = form.save(commit=False)
            if form.cleaned_data.get('remove_image') and 'image' not in request.FILES:
                if updated_item.image:
                    updated_item.image.delete(save=False)
                updated_item.image = None
            updated_item.save()
            if (
                'image' in request.FILES
                and previous_image_name
                and storage is not None
                and updated_item.image
                and updated_item.image.name != previous_image_name
            ):
                storage.delete(previous_image_name)
            after = snapshot_item(updated_item)
            old_diff, new_diff = compute_item_diff(before, after)
            if old_diff or new_diff:
                action_type = (
                    ItemActionLog.ACTION_STATUS_CHANGED
                    if set(new_diff.keys()) == {'status'}
                    else ItemActionLog.ACTION_UPDATED
                )
                log_item_action(
                    action=action_type,
                    item=updated_item,
                    actor=request.user,
                    old_data=old_diff,
                    new_data=new_diff,
                    summary=f'Updated fields: {", ".join(sorted(new_diff.keys()))}.',
                )
            messages.success(
                request,
                f'Item "{updated_item.title}" ({updated_item.tracking_code}) has been updated.',
            )
            return redirect('item_detail', pk=updated_item.pk)
        messages.error(request, 'Please correct the errors below before saving changes.')
    else:
        form = LostFoundItemForm(instance=item)

    return render(
        request,
        'portal/item_form.html',
        {
            'form': form,
            'item': item,
            'is_edit': True,
        },
    )


@login_required
def item_delete(request, pk):
    item = get_object_or_404(
        LostFoundItem.objects.select_related('category', 'reported_by'),
        pk=pk,
    )
    is_staff = is_portal_staff(request.user)
    can_delete = is_administrator(request.user) or (
        not is_staff and item.reported_by_id == request.user.id
    )
    if not can_delete:
        msg = (
            'Only an Administrator can permanently delete item records.'
            if is_staff
            else 'You do not have permission to delete this item.'
        )
        messages.warning(request, msg)
        return redirect('item_detail', pk=item.pk)

    if request.method == 'POST':
        tracking_code = item.tracking_code
        title = item.title
        before = snapshot_item(item)
        log_item_action(
            action=ItemActionLog.ACTION_DELETED,
            item=None,
            item_tracking_code=tracking_code,
            item_title=title,
            actor=request.user,
            old_data=before,
            new_data={},
            summary=f'Permanently deleted item "{title}" ({tracking_code}).',
        )
        item.delete()
        messages.success(
            request,
            f'Item "{title}" ({tracking_code}) has been permanently deleted.',
        )
        return redirect('item_list')

    return render(request, 'portal/item_confirm_delete.html', {'item': item})


def _close_other_pending_claims(item, reviewer, approved_claim=None):
    """Mark any remaining pending claims on a released item as rejected."""
    qs = item.claims.filter(status=ClaimRequest.STATUS_PENDING)
    if approved_claim is not None:
        qs = qs.exclude(pk=approved_claim.pk)
    now = timezone.now()
    for other_claim in qs:
        other_claim.status = ClaimRequest.STATUS_REJECTED
        other_claim.reviewed_by = reviewer
        other_claim.reviewed_at = now
        if not other_claim.verification_notes:
            other_claim.verification_notes = 'Item released to verified owner.'
        other_claim.save(
            update_fields=['status', 'reviewed_by', 'reviewed_at', 'verification_notes']
        )


@login_required
@require_POST
def claim_update_status(request, pk):
    claim = get_object_or_404(
        ClaimRequest.objects.select_related('item', 'claimant'),
        pk=pk,
    )
    item = claim.item

    if not is_portal_staff(request.user):
        messages.warning(request, 'You do not have permission to update this claim.')
        return redirect('item_detail', pk=item.pk)

    new_status = (request.POST.get('status') or request.POST.get('action') or '').upper()
    verification_notes = (request.POST.get('verification_notes') or '').strip()

    if new_status == ClaimRequest.STATUS_APPROVED:
        old_item_status = item.status
        old_claim_status = claim.status
        claim.status = ClaimRequest.STATUS_APPROVED
        claim.reviewed_by = request.user
        claim.reviewed_at = timezone.now()
        if verification_notes:
            claim.verification_notes = verification_notes
        claim.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'verification_notes'])

        claimer_name = (request.POST.get('released_to_name') or '').strip() or (
            claim.claimant.get_full_name() or claim.claimant.username
        )
        claimer_id = (request.POST.get('released_to_id') or '').strip()
        item.status = LostFoundItem.STATUS_RETURNED
        item.released_at = timezone.now()
        item.released_by = request.user
        item.released_to_name = claimer_name
        if claimer_id:
            item.released_to_id = claimer_id
        item.save(
            update_fields=[
                'status',
                'released_at',
                'released_by',
                'released_to_name',
                'released_to_id',
                'updated_at',
            ]
        )
        _close_other_pending_claims(item, request.user, approved_claim=claim)
        log_item_action(
            action=ItemActionLog.ACTION_CLAIM_VERIFIED,
            item=item,
            actor=request.user,
            old_data={'claim_status': old_claim_status, 'item_status': old_item_status},
            new_data={
                'claim_code': claim.claim_code,
                'claim_status': claim.status,
                'item_status': item.status,
                'released_to_name': claimer_name,
                'released_to_id': claimer_id,
                'verification_notes': claim.verification_notes,
            },
            summary=f'Approved claim {claim.claim_code} for {claim.claimant.username}; item marked Returned.',
        )
        messages.success(
            request,
            f'Claim {claim.claim_code} approved for pickup. Item {item.tracking_code} is now marked as Returned.',
        )
    elif new_status == ClaimRequest.STATUS_REJECTED:
        old_claim_status = claim.status
        old_item_status = item.status
        claim.status = ClaimRequest.STATUS_REJECTED
        claim.reviewed_by = request.user
        claim.reviewed_at = timezone.now()
        if verification_notes:
            claim.verification_notes = verification_notes
        claim.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'verification_notes'])

        has_active_claims = item.claims.filter(
            status__in=[ClaimRequest.STATUS_PENDING, ClaimRequest.STATUS_APPROVED]
        ).exists()
        if not has_active_claims and item.status == LostFoundItem.STATUS_PENDING:
            item.status = LostFoundItem.STATUS_UNCLAIMED
            item.save(update_fields=['status', 'updated_at'])
        log_item_action(
            action=ItemActionLog.ACTION_CLAIM_VERIFIED,
            item=item,
            actor=request.user,
            old_data={'claim_status': old_claim_status, 'item_status': old_item_status},
            new_data={
                'claim_code': claim.claim_code,
                'claim_status': claim.status,
                'item_status': item.status,
            },
            summary=f'Rejected claim {claim.claim_code} for {claim.claimant.username}.',
        )
        messages.info(request, f'Claim {claim.claim_code} has been rejected.')
    else:
        messages.error(request, 'Invalid claim status action.')

    return redirect(_safe_next_url(request, reverse('item_detail', args=[item.pk])))


@staff_required
def admin_panel(request):
    is_admin = is_administrator(request.user)
    admin_only_tabs = {'history', 'categories', 'users'}
    valid_tabs = {'overview', 'claims', 'items', 'history', 'categories', 'users'}
    active_tab = (request.GET.get('tab') or 'overview').strip().lower()
    if active_tab not in valid_tabs:
        active_tab = 'overview'
    if active_tab in admin_only_tabs and not is_admin:
        messages.warning(
            request,
            'Administrator permission is required to access that section.',
        )
        return redirect(f"{reverse('admin_panel')}?tab=overview")

    page_size = getattr(settings, 'ADMIN_PAGE_SIZE', 25)
    overview_limit = getattr(settings, 'ADMIN_OVERVIEW_RECENT_LIMIT', 5)

    # Claims queue filtering
    claim_status = (request.GET.get('claim_status') or '').strip().upper()
    claim_query = (request.GET.get('cq') or '').strip()
    claims_qs = (
        ClaimRequest.objects.select_related('item', 'item__category', 'claimant', 'reviewed_by')
        .annotate(
            pending_priority=Case(
                When(status=ClaimRequest.STATUS_PENDING, then=0),
                default=1,
                output_field=IntegerField(),
            )
        )
        .order_by('pending_priority', '-submitted_at')
    )
    if claim_status in {
        ClaimRequest.STATUS_PENDING,
        ClaimRequest.STATUS_APPROVED,
        ClaimRequest.STATUS_REJECTED,
    }:
        claims_qs = claims_qs.filter(status=claim_status)
    else:
        claim_status = ''

    if claim_query:
        claims_qs = claims_qs.filter(
            Q(claim_code__icontains=claim_query)
            | Q(item__tracking_code__icontains=claim_query)
            | Q(item__title__icontains=claim_query)
            | Q(claimant__username__icontains=claim_query)
            | Q(proof_description__icontains=claim_query)
        )

    # Items management filtering
    item_query = (request.GET.get('iq') or '').strip()
    item_status = (request.GET.get('istatus') or '').strip().upper()
    item_report_type = (request.GET.get('ireport_type') or '').strip().upper()
    item_category = (request.GET.get('icategory') or '').strip()
    item_in_storage = (request.GET.get('istorage') or '').strip() == '1'
    items_qs = (
        LostFoundItem.objects.select_related(
            'category', 'reported_by', 'received_by', 'released_by'
        )
        .annotate(
            claims_total=Count('claims', distinct=True),
            pending_claims_total=Count(
                'claims',
                filter=Q(claims__status=ClaimRequest.STATUS_PENDING),
                distinct=True,
            ),
        )
        .order_by('-created_at')
    )
    if item_query:
        items_qs = items_qs.filter(
            Q(title__icontains=item_query)
            | Q(tracking_code__icontains=item_query)
            | Q(location__icontains=item_query)
            | Q(storage_location__icontains=item_query)
            | Q(reported_by__username__icontains=item_query)
        )
    if item_status:
        items_qs = items_qs.filter(status=item_status)
    if item_report_type:
        items_qs = items_qs.filter(report_type=item_report_type)
    if item_category.isdigit():
        items_qs = items_qs.filter(category_id=int(item_category))
    else:
        item_category = ''
    if item_in_storage:
        items_qs = items_qs.exclude(status=LostFoundItem.STATUS_RETURNED).filter(
            Q(report_type=LostFoundItem.REPORT_TYPE_FOUND) | ~Q(storage_location='')
        )

    # Action history filtering (Administrator only)
    history_query = (request.GET.get('hq') or '').strip()
    history_action = (request.GET.get('haction') or '').strip().upper()
    logs_qs = ItemActionLog.objects.select_related('item', 'actor').all()
    if history_action in {choice[0] for choice in ItemActionLog.ACTION_CHOICES}:
        logs_qs = logs_qs.filter(action=history_action)
    else:
        history_action = ''
    if history_query:
        logs_qs = logs_qs.filter(
            Q(item_tracking_code__icontains=history_query)
            | Q(item_title__icontains=history_query)
            | Q(actor_username__icontains=history_query)
            | Q(summary__icontains=history_query)
        )

    # Categories with item counts
    categories_qs = Category.objects.annotate(item_count=Count('items')).order_by('name')

    # Users with activity counts & role resolution
    user_query = (request.GET.get('uq') or '').strip()
    users_qs = (
        User.objects.select_related('portal_profile')
        .annotate(
            reported_count=Count('reported_items', distinct=True),
            claims_count=Count('claims', distinct=True),
        )
        .order_by('-is_superuser', '-is_staff', 'username')
    )
    if user_query:
        users_qs = users_qs.filter(
            Q(username__icontains=user_query)
            | Q(first_name__icontains=user_query)
            | Q(last_name__icontains=user_query)
            | Q(email__icontains=user_query)
        )

    claims_page = Paginator(claims_qs, page_size).get_page(request.GET.get('cpage'))
    items_page = Paginator(items_qs, page_size).get_page(request.GET.get('ipage'))
    logs_page = Paginator(logs_qs, page_size).get_page(request.GET.get('hpage'))
    users_page = Paginator(users_qs, page_size).get_page(request.GET.get('upage'))
    for account in users_page:
        account.effective_role = get_user_role(account)

    in_storage_count = (
        LostFoundItem.objects.exclude(status=LostFoundItem.STATUS_RETURNED)
        .filter(Q(report_type=LostFoundItem.REPORT_TYPE_FOUND) | ~Q(storage_location=''))
        .count()
    )

    context = {
        'active_tab': active_tab,
        'in_storage_items': in_storage_count,
        'total_items': LostFoundItem.objects.count(),
        'unclaimed_items': LostFoundItem.objects.filter(
            status=LostFoundItem.STATUS_UNCLAIMED
        ).count(),
        'pending_claims_count': ClaimRequest.objects.filter(
            status=ClaimRequest.STATUS_PENDING
        ).count(),
        'approved_claims_count': ClaimRequest.objects.filter(
            status=ClaimRequest.STATUS_APPROVED
        ).count(),
        'returned_items': LostFoundItem.objects.filter(
            status=LostFoundItem.STATUS_RETURNED
        ).count(),
        'recently_added_items': LostFoundItem.objects.select_related(
            'category', 'reported_by'
        ).order_by('-created_at')[:overview_limit],
        'recently_updated_items': LostFoundItem.objects.select_related(
            'category', 'reported_by'
        ).order_by('-updated_at')[:overview_limit],
        'total_categories': categories_qs.count(),
        'total_users': User.objects.count(),
        'staff_users_count': User.objects.filter(is_staff=True).count(),
        'claims': claims_page,
        'claim_status': claim_status,
        'claim_query': claim_query,
        'claim_status_choices': ClaimRequest.STATUS_CHOICES,
        'items': items_page,
        'item_query': item_query,
        'item_status': item_status,
        'item_report_type': item_report_type,
        'item_category': item_category,
        'item_in_storage': item_in_storage,
        'item_status_choices': LostFoundItem.STATUS_CHOICES,
        'item_report_type_choices': LostFoundItem.REPORT_TYPE_CHOICES,
        'action_logs': logs_page,
        'history_query': history_query,
        'history_action': history_action,
        'history_action_choices': ItemActionLog.ACTION_CHOICES,
        'total_logs_count': ItemActionLog.objects.count(),
        'categories': categories_qs,
        'category_form': CategoryForm(),
        'users': users_page,
        'user_query': user_query,
        'role_choices': UserProfile.ROLE_CHOICES,
    }
    return render(request, 'portal/admin_panel.html', context)


@staff_required
def admin_receive_item(request):
    if request.method == 'POST':
        form = ReceiveItemForm(request.POST, request.FILES, current_user=request.user)
        if form.is_valid():
            item = form.save(commit=False)
            item.reported_by = request.user
            item.status = LostFoundItem.STATUS_UNCLAIMED
            item.save()
            log_item_action(
                action=ItemActionLog.ACTION_RECEIVED,
                item=item,
                actor=request.user,
                new_data=snapshot_item(item),
                summary=(
                    f'Received into storage ({item.storage_location}) from {item.turned_in_by}; '
                    f'received by {item.received_by.username if item.received_by else request.user.username}.'
                ),
            )
            messages.success(
                request,
                f'Item {item.tracking_code} ("{item.title}") registered into storage.',
            )
            return redirect('item_detail', pk=item.pk)
        messages.error(request, 'Please correct the errors below before registering the item.')
    else:
        form = ReceiveItemForm(current_user=request.user)

    return render(request, 'portal/admin_receive.html', {'form': form})


@staff_required
def admin_receive_existing_item(request, pk):
    """Record receiving custody details for an already-reported item."""
    item = get_object_or_404(
        LostFoundItem.objects.select_related('category', 'reported_by', 'received_by'),
        pk=pk,
    )
    if item.status == LostFoundItem.STATUS_RETURNED:
        messages.warning(request, f'Item {item.tracking_code} has already been returned.')
        return redirect('item_detail', pk=item.pk)

    if request.method == 'POST':
        before = snapshot_item(item)
        form = ReceiveExistingItemForm(
            request.POST,
            request.FILES,
            current_user=request.user,
        )
        if form.is_valid():
            item.turned_in_by = form.cleaned_data['turned_in_by']
            item.storage_location = form.cleaned_data['storage_location']
            item.received_at = form.cleaned_data['received_at']
            item.received_by = form.cleaned_data['received_by']
            update_fields = [
                'turned_in_by',
                'storage_location',
                'received_at',
                'received_by',
                'updated_at',
            ]
            if form.cleaned_data.get('image'):
                if item.image:
                    item.image.delete(save=False)
                item.image = form.cleaned_data['image']
                update_fields.append('image')
            item.save(update_fields=update_fields)
            after = snapshot_item(item)
            old_diff, new_diff = compute_item_diff(before, after)
            log_item_action(
                action=ItemActionLog.ACTION_RECEIVED,
                item=item,
                actor=request.user,
                old_data=old_diff,
                new_data=new_diff or after,
                summary=(
                    f'Received into storage ({item.storage_location}) from {item.turned_in_by}; '
                    f'received by {item.received_by.username if item.received_by else request.user.username}.'
                ),
            )
            messages.success(
                request,
                f'Custody details recorded for {item.tracking_code} in {item.storage_location}.',
            )
            return redirect('item_detail', pk=item.pk)
        messages.error(request, 'Please correct the errors below before saving custody details.')
    else:
        initial = {
            'turned_in_by': item.turned_in_by,
            'storage_location': item.storage_location,
        }
        if item.received_at:
            initial['received_at'] = timezone.localtime(item.received_at).strftime('%Y-%m-%dT%H:%M')
        if item.received_by_id:
            initial['received_by'] = item.received_by_id
        form = ReceiveExistingItemForm(initial=initial, current_user=request.user)

    return render(
        request,
        'portal/admin_receive.html',
        {'form': form, 'existing_item': item},
    )


@staff_required
def admin_release_item(request, pk):
    item = get_object_or_404(
        LostFoundItem.objects.select_related('category', 'reported_by', 'received_by', 'released_by'),
        pk=pk,
    )
    claims = item.claims.select_related('claimant', 'reviewed_by').all()

    if request.method == 'POST':
        if item.status == LostFoundItem.STATUS_RETURNED:
            messages.warning(request, f'Item {item.tracking_code} has already been released.')
            return redirect('item_detail', pk=item.pk)

        form = ReleaseItemForm(request.POST, current_user=request.user)
        if form.is_valid():
            before = snapshot_item(item)
            item.released_to_name = form.cleaned_data['released_to_name']
            item.released_to_id = form.cleaned_data['released_to_id']
            item.released_at = form.cleaned_data['released_at']
            item.released_by = form.cleaned_data['released_by']
            item.status = LostFoundItem.STATUS_RETURNED
            item.save(
                update_fields=[
                    'released_to_name',
                    'released_to_id',
                    'released_at',
                    'released_by',
                    'status',
                    'updated_at',
                ]
            )

            notes = (form.cleaned_data.get('verification_notes') or '').strip()
            selected_claim_id = (request.POST.get('claim_id') or '').strip()
            linked_claim = None
            if selected_claim_id.isdigit():
                linked_claim = item.claims.filter(pk=int(selected_claim_id)).first()
                if linked_claim:
                    linked_claim.status = ClaimRequest.STATUS_APPROVED
                    linked_claim.reviewed_by = request.user
                    linked_claim.reviewed_at = timezone.now()
                    if notes:
                        linked_claim.verification_notes = notes
                    linked_claim.save(
                        update_fields=['status', 'reviewed_by', 'reviewed_at', 'verification_notes']
                    )

            _close_other_pending_claims(item, request.user, approved_claim=linked_claim)

            after = snapshot_item(item)
            old_diff, new_diff = compute_item_diff(before, after)
            new_diff['released_by'] = (
                item.released_by.username if item.released_by else request.user.username
            )
            new_diff['released_at'] = item.released_at.isoformat() if item.released_at else ''
            if notes:
                new_diff['verification_notes'] = notes
            log_item_action(
                action=ItemActionLog.ACTION_RELEASED,
                item=item,
                actor=request.user,
                old_data=old_diff or {'status': before.get('status')},
                new_data=new_diff,
                summary=(
                    f'Released item {item.tracking_code} to {item.released_to_name} '
                    f'and removed from public showcase.'
                ),
            )
            messages.success(
                request,
                f'Item {item.tracking_code} released to {item.released_to_name} and marked Returned.',
            )
            return redirect('item_detail', pk=item.pk)
        messages.error(request, 'Please provide valid release & claimer verification details.')
    else:
        initial = {}
        pending_claim = claims.filter(status=ClaimRequest.STATUS_PENDING).first()
        if pending_claim:
            initial['released_to_name'] = (
                pending_claim.claimant.get_full_name() or pending_claim.claimant.username
            )
        form = ReleaseItemForm(initial=initial, current_user=request.user)

    return render(
        request,
        'portal/admin_release.html',
        {
            'item': item,
            'claims': claims,
            'form': form,
        },
    )


@staff_required
@require_POST
def admin_item_status(request, pk):
    item = get_object_or_404(LostFoundItem, pk=pk)
    new_status = (request.POST.get('status') or '').strip().upper()
    valid_statuses = {choice[0] for choice in LostFoundItem.STATUS_CHOICES}

    if new_status not in valid_statuses:
        messages.error(request, 'Invalid item status selected.')
    else:
        old_status = item.status
        if old_status != new_status:
            item.status = new_status
            item.save(update_fields=['status', 'updated_at'])
            log_item_action(
                action=ItemActionLog.ACTION_STATUS_CHANGED,
                item=item,
                actor=request.user,
                old_data={'status': old_status},
                new_data={'status': new_status},
                summary=f'Changed status from {old_status} to {new_status}.',
            )
        messages.success(
            request,
            f'Item {item.tracking_code} status updated to {item.get_status_display()}.',
        )

    fallback = f"{reverse('admin_panel')}?tab=items"
    return redirect(_safe_next_url(request, fallback))


@admin_only
@require_POST
def admin_category_create(request):
    form = CategoryForm(request.POST)
    if form.is_valid():
        category = form.save()
        messages.success(request, f'Category "{category.name}" created.')
    else:
        error_texts = []
        for field_errors in form.errors.values():
            error_texts.extend(field_errors)
        messages.error(request, ' '.join(error_texts) or 'Could not create category.')
    return redirect(f"{reverse('admin_panel')}?tab=categories")


@admin_only
@require_POST
def admin_category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    item_count = category.items.count()
    if item_count > 0:
        messages.warning(
            request,
            f'Cannot delete "{category.name}" while {item_count} item(s) are assigned to it.',
        )
    else:
        name = category.name
        category.delete()
        messages.success(request, f'Category "{name}" deleted.')
    return redirect(f"{reverse('admin_panel')}?tab=categories")


def _can_modify_target_user(request, target_user, self_error_msg):
    """Validate that the acting administrator may alter the target user account."""
    if target_user.pk == request.user.pk:
        messages.warning(request, self_error_msg)
        return False
    if target_user.is_superuser and not request.user.is_superuser:
        messages.warning(request, 'Only a superuser can modify another superuser account.')
        return False
    return True


@admin_only
@require_POST
def admin_user_toggle_staff(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    if _can_modify_target_user(
        request,
        target_user,
        'You cannot change your own staff status.',
    ):
        if is_portal_staff(target_user):
            set_user_role(target_user, UserProfile.ROLE_STUDENT)
            messages.success(
                request,
                f'User "{target_user.username}" role updated to Student.',
            )
        else:
            set_user_role(target_user, UserProfile.ROLE_CLERK)
            messages.success(
                request,
                f'User "{target_user.username}" role updated to Clerk (Staff).',
            )
    return redirect(f"{reverse('admin_panel')}?tab=users")


@admin_only
@require_POST
def admin_user_set_role(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    new_role = (request.POST.get('role') or '').strip().upper()
    valid_roles = {choice[0] for choice in UserProfile.ROLE_CHOICES}
    if new_role not in valid_roles:
        messages.error(request, 'Invalid role selected.')
    elif _can_modify_target_user(
        request,
        target_user,
        'You cannot change your own role.',
    ):
        if target_user.is_superuser and new_role != UserProfile.ROLE_ADMINISTRATOR:
            messages.warning(
                request,
                'Revoke superuser status in Django Admin before downgrading a superuser role.',
            )
        else:
            profile = set_user_role(target_user, new_role)
            messages.success(
                request,
                f'User "{target_user.username}" role updated to {profile.get_role_display()}.',
            )
    return redirect(f"{reverse('admin_panel')}?tab=users")


@admin_only
@require_POST
def admin_user_toggle_active(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    if _can_modify_target_user(
        request,
        target_user,
        'You cannot deactivate your own account.',
    ):
        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=['is_active'])
        if target_user.is_active:
            messages.success(request, f'User "{target_user.username}" has been activated.')
        else:
            messages.success(request, f'User "{target_user.username}" has been deactivated.')
    return redirect(f"{reverse('admin_panel')}?tab=users")
