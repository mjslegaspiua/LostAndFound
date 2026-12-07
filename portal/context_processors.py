from django.conf import settings

from .models import get_user_role, is_administrator, is_clerk, is_portal_staff


def portal_role(request):
    timeout_seconds = getattr(settings, 'SESSION_IDLE_TIMEOUT', 1800)
    user = getattr(request, 'user', None)
    return {
        'session_timeout_minutes': max(1, timeout_seconds // 60),
        'site_name': getattr(settings, 'PORTAL_SITE_NAME', 'UA ASSUMPTIONFIND'),
        'institution_name': getattr(
            settings,
            'PORTAL_INSTITUTION_NAME',
            'University of the Assumption',
        ),
        'course_code': getattr(settings, 'PORTAL_COURSE_CODE', 'C-PEITEL2B'),
        'tracking_code_prefix': getattr(settings, 'TRACKING_CODE_PREFIX', 'UA-LF-'),
        'user_role': get_user_role(user),
        'is_administrator': is_administrator(user),
        'is_clerk': is_clerk(user),
        'is_portal_staff': is_portal_staff(user),
    }
