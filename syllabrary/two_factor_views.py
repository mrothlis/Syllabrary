"""The two-factor sign-in pages: give a code, set up an app, and manage your own setup."""

from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from . import audit, two_factor
from .models import SiteSettings, TwoFactorDevice

NEW_SECRET_KEY = "two_factor_new_secret"


class CodeForm(forms.Form):
    code = forms.CharField(label="Code", max_length=20, strip=True)


def _issuer() -> str:
    return (SiteSettings.load().site_title or "Syllabrary")[:60]


LOCKED_MESSAGE = f"Too many wrong codes. Wait {two_factor.LOCK_MINUTES} minutes, then try again with the newest code."


def _check(device, code: str) -> bool:
    """A current app code (each used once). Refused while the device is locked."""
    if two_factor.locked(device):
        return False
    step = two_factor.matching_step(device.secret, code, after=device.last_step)
    if step is not None:
        device.last_step = step
        device.last_used = timezone.now()
        device.failures = 0
        device.locked_until = None
        device.save(update_fields=["last_step", "last_used", "failures", "locked_until"])
        return True
    return False


def _finish(request, how: str):
    request.session.pop(two_factor.SESSION_KEY, None)
    request.session.pop(two_factor.FAILURES_KEY, None)
    request.session.cycle_key()
    audit.record("auth.two_factor", request, method=how)


def _failed(request, device) -> bool:
    """Count a wrong code on the device (signing in again doesn't reset it) and in
    the session; after MAX_FAILURES the device locks and the person is signed out.
    True if signed out."""
    failures = request.session.get(two_factor.FAILURES_KEY, 0) + 1
    request.session[two_factor.FAILURES_KEY] = failures
    audit.record("auth.two_factor_failed", request, attempt=failures)
    if two_factor.record_failure(device):
        audit.record("auth.two_factor_locked", request, minutes=two_factor.LOCK_MINUTES)
    if failures >= two_factor.MAX_FAILURES:
        logout(request)
        messages.error(request, "Too many wrong codes, so you were signed out. Sign in again to try again.")
        return True
    return False


@never_cache
@sensitive_post_parameters("code")
def verify(request):
    """After a password sign-in: the code from the app, or a recovery code."""
    if not request.user.is_authenticated:
        return redirect("login")
    nxt = request.POST.get("next") or request.GET.get("next")
    if not two_factor.pending(request):
        return redirect(two_factor.safe_next(request, nxt))
    device = two_factor.device_for(request.user)
    if device is None:
        return redirect(reverse("two_factor_setup") + ("?" + urlencode({"next": nxt}) if nxt else ""))
    form = CodeForm(request.POST or None)
    error = ""
    if request.method == "POST" and form.is_valid():
        code = form.cleaned_data["code"]
        if two_factor.locked(device):
            return render(
                request,
                "registration/two_factor_verify.html",
                {"form": form, "error": LOCKED_MESSAGE, "next": nxt or ""},
            )
        if _check(device, code):
            _finish(request, "app")
            return redirect(two_factor.safe_next(request, nxt))
        if two_factor.use_recovery_code(device, code):
            device.failures = 0
            device.locked_until = None
            device.save(update_fields=["failures", "locked_until"])
            _finish(request, "recovery code")
            left = device.recovery_codes_left
            messages.warning(
                request,
                f"You signed in with a recovery code. {left} left. "
                "If you lost your phone, set up two-factor sign-in again on your account's two-factor page.",
            )
            return redirect(two_factor.safe_next(request, nxt))
        if _failed(request, device):
            return redirect("login")
        error = "That code didn't work. Check the time on your phone is right, and use the newest code."
    return render(request, "registration/two_factor_verify.html", {"form": form, "error": error, "next": nxt or ""})


@never_cache
@login_required
@sensitive_post_parameters("code")
def setup(request):
    """Connect an authenticator app: scan the QR code, then type one code to prove it works."""
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    confirmed = two_factor.device_for(request.user)
    if confirmed is not None and two_factor.pending(request):
        return redirect(reverse("two_factor_verify") + ("?" + urlencode({"next": nxt}) if nxt else ""))
    if confirmed is not None and not request.session.get("two_factor_resetting"):
        return redirect("two_factor_manage")
    # The new key waits in the session until the first code proves the app has it.
    secret = request.session.get(NEW_SECRET_KEY)
    if not secret:
        secret = request.session[NEW_SECRET_KEY] = two_factor.new_secret()
    form = CodeForm(request.POST or None)
    error = ""
    if request.method == "POST" and form.is_valid():
        step = two_factor.matching_step(secret, form.cleaned_data["code"])
        if step is not None:
            codes = two_factor.new_recovery_codes()
            TwoFactorDevice.objects.update_or_create(
                user=request.user,
                defaults={
                    "secret": secret,
                    "confirmed": timezone.now(),
                    "last_step": step,
                    "last_used": timezone.now(),
                    "recovery_codes": two_factor.hash_codes(codes),
                },
            )
            request.session.pop(NEW_SECRET_KEY, None)
            request.session.pop("two_factor_resetting", None)
            _finish(request, "set up")
            audit.record("auth.two_factor_set_up", request)
            return render(
                request,
                "registration/two_factor_codes.html",
                {"codes": codes, "next": two_factor.safe_next(request, nxt), "first_time": True},
            )
        error = "That code didn't match. Make sure you scanned this page's QR code, and type the newest code."
    uri = two_factor.setup_uri(secret, request.user.get_username(), _issuer())
    return render(
        request,
        "registration/two_factor_setup.html",
        {
            "form": form,
            "error": error,
            "next": nxt,
            "qr": two_factor.qr_svg(uri),
            "key": two_factor.grouped(secret),
            "secret": secret,
            "required": two_factor.required_for(request.user),
            "pending": two_factor.pending(request),
        },
    )


@never_cache
@login_required
@sensitive_post_parameters("code")
def manage(request):
    """Your own two-factor setup: new recovery codes, a new phone, or (if allowed) turn it off."""
    if two_factor.pending(request):
        return redirect("two_factor_verify")
    device = two_factor.device_for(request.user)
    form = CodeForm(request.POST or None)
    error = ""
    policy_requires = two_factor.policy() == "everyone" or (
        two_factor.policy() == "admins" and (request.user.is_staff or request.user.is_superuser)
    )
    if request.method == "POST" and device is not None and form.is_valid():
        action = request.POST.get("action")
        if not _check(device, form.cleaned_data["code"]):
            error = (
                LOCKED_MESSAGE
                if two_factor.locked(device)
                else "That code didn't work. Type the newest code from your app."
            )
        elif action == "codes":
            codes = two_factor.new_recovery_codes()
            device.recovery_codes = two_factor.hash_codes(codes)
            device.save(update_fields=["recovery_codes"])
            audit.record("auth.two_factor_new_codes", request)
            return render(
                request, "registration/two_factor_codes.html", {"codes": codes, "next": reverse("two_factor_manage")}
            )
        elif action == "new-phone":
            request.session["two_factor_resetting"] = True
            return redirect("two_factor_setup")
        elif action == "off" and not policy_requires:
            device.delete()
            audit.record("auth.two_factor_turned_off", request)
            messages.success(request, "Two-factor sign-in is off for your account.")
            return redirect("two_factor_manage")
    return render(
        request,
        "registration/two_factor_manage.html",
        {"device": device, "form": form, "error": error, "policy_requires": policy_requires},
    )
