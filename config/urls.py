from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path
from django.views.generic import RedirectView

from syllabrary import two_factor_views
from syllabrary.login_throttle import ThrottledAdminAuthenticationForm, ThrottledAuthenticationForm

admin.site.login_form = ThrottledAdminAuthenticationForm

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "accounts/login/", auth_views.LoginView.as_view(authentication_form=ThrottledAuthenticationForm), name="login"
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/two-factor/", two_factor_views.verify, name="two_factor_verify"),
    path("accounts/two-factor/setup/", two_factor_views.setup, name="two_factor_setup"),
    path("accounts/two-factor/manage/", two_factor_views.manage, name="two_factor_manage"),
    path("accounts/password/", auth_views.PasswordChangeView.as_view(), name="password_change"),
    path("accounts/password/done/", auth_views.PasswordChangeDoneView.as_view(), name="password_change_done"),
    path("lti/", include("integrations.lms.urls")),
    path("", include("syllabrary.urls")),
]

# Single sign-on, through django-allauth. Only the SAML / OpenID Connect
# endpoints are used; allauth's own account pages (sign-up, password reset,
# email management) send people to the normal sign-in page instead.
sso_urlpatterns = [
    path(
        "sso/",
        include(
            [
                re_path(
                    r"^(?:login|signup|logout|password|email|reauthenticate|inactive|confirm-email|code|3rdparty/?$|3rdparty/signup)",
                    RedirectView.as_view(pattern_name="login", query_string=True),
                ),
                path("", include("allauth.urls")),
            ]
        ),
    ),
]
if settings.SSO_ENABLED:
    urlpatterns = sso_urlpatterns + urlpatterns
