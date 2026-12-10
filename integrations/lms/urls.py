from django.urls import path

from . import canvas, views

app_name = "lti"

# LMS platforms POST to login, launch and the Deep Linking pages from another
# origin, so CSRF tokens cannot apply there; those views validate signed JWTs,
# a single-use state and nonce, or a signed launch token instead. The continue
# and link-account pages open in a new tab on this site and use CSRF as usual.
urlpatterns = [
    path("login/", views.oidc_login, name="login"),
    path("launch/", views.launch, name="launch"),
    path("jwks.json", views.jwks, name="jwks"),
    path("canvas.json", canvas.config, name="canvas_config"),
    path("link-course/", views.link_course, name="link_course"),
    path("deep-link/", views.deep_link, name="deep_link"),
    path("continue/<str:token>/", views.continue_to_editor, name="continue"),
    path("link-account/<str:token>/", views.link_account, name="link_account"),
    path("setup/", views.setup, name="setup"),
]
