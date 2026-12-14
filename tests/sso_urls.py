"""URLs with single sign-on mounted, for tests (config.urls adds them only when SSO is set up)."""

from config.urls import sso_urlpatterns
from config.urls import urlpatterns as base

urlpatterns = sso_urlpatterns + base
