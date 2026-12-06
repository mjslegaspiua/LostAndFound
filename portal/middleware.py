import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout


class SessionIdleTimeoutMiddleware:
    """Log out authenticated sessions after configured inactivity duration."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            timeout_seconds = getattr(settings, 'SESSION_IDLE_TIMEOUT', 1800)
            now = int(time.time())
            last_activity = request.session.get('last_activity')
            if last_activity is not None and (now - int(last_activity)) > timeout_seconds:
                logout(request)
                messages.warning(
                    request,
                    'Your session expired due to inactivity. Please sign in again.',
                )
            else:
                request.session['last_activity'] = now

        return self.get_response(request)
