from .models import ItemActionLog

TRACKED_ITEM_FIELDS = (
    'title',
    'category',
    'report_type',
    'status',
    'location',
    'date_reported',
    'description',
    'verification_hint',
    'storage_location',
    'turned_in_by',
    'released_to_name',
    'released_to_id',
    'image',
)


def snapshot_item(item):
    """Capture a JSON-serializable snapshot of key item fields."""
    return {
        'tracking_code': item.tracking_code,
        'title': item.title,
        'category': item.category.name if item.category_id else '',
        'report_type': item.report_type,
        'status': item.status,
        'location': item.location,
        'date_reported': item.date_reported.isoformat() if item.date_reported else '',
        'description': item.description,
        'verification_hint': item.verification_hint,
        'storage_location': item.storage_location,
        'turned_in_by': item.turned_in_by,
        'released_to_name': item.released_to_name,
        'released_to_id': item.released_to_id,
        'image': item.image.name if item.image else '',
    }


def compute_item_diff(before_snapshot, after_snapshot):
    """Return (old_changed, new_changed) dicts containing only fields that changed."""
    old_changed = {}
    new_changed = {}
    for key in before_snapshot:
        old_val = before_snapshot.get(key)
        new_val = after_snapshot.get(key)
        if old_val != new_val:
            old_changed[key] = old_val
            new_changed[key] = new_val
    return old_changed, new_changed


def log_item_action(
    *,
    action,
    item=None,
    item_tracking_code='',
    item_title='',
    actor=None,
    old_data=None,
    new_data=None,
    summary='',
):
    """Create an ItemActionLog record preserving item identifiers and actor name."""
    code = item.tracking_code if item is not None else item_tracking_code
    title = item.title if item is not None else item_title
    username = actor.username if actor and getattr(actor, 'is_authenticated', False) else (
        getattr(actor, 'username', '') if actor else ''
    )
    return ItemActionLog.objects.create(
        item=item,
        item_tracking_code=code,
        item_title=title,
        action=action,
        actor=actor if actor and getattr(actor, 'pk', None) else None,
        actor_username=username or 'system',
        old_data=old_data or {},
        new_data=new_data or {},
        summary=summary,
    )
