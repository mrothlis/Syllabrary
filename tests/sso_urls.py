"""URLs with campus sign-in mounted, for tests (config.urls adds them only when SSO is set up)."""

from config.urls import sso_urlpatterns
from config.urls import urlpatterns as base

urlpatterns = sso_urlpatterns + base
