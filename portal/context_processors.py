from django.conf import settings


def portal_role(request):
    timeout_seconds = getattr(settings, 'SESSION_IDLE_TIMEOUT', 1800)
    return {
        'session_timeout_minutes': max(1, timeout_seconds // 60),
    }
