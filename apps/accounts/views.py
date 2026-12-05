from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.services.otp import OTPError, OTPInvalid, request_code, verify_code
from apps.tickets.models import Ticket

from .forms import CodeForm, PhoneForm


def _client_ip(request):
    # REMOTE_ADDR is supplied by the trusted reverse proxy; never trust client X-Forwarded-For.
    return request.META.get("REMOTE_ADDR", "")


@never_cache
@require_http_methods(["GET", "POST"])
def login_request(request):
    if request.user.is_authenticated:
        return redirect("accounts:cabinet")
    if request.method == "GET":
        next_path = request.GET.get("next", "")
        if next_path.startswith("/") and url_has_allowed_host_and_scheme(
            next_path, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            request.session["otp_next"] = next_path
        else:
            request.session.pop("otp_next", None)
    form = PhoneForm(request.POST or None)
    available = settings.SMS_BACKEND != "disabled"
    if request.method == "POST":
        if not available:
            form.add_error(None, "Вход по SMS пока недоступен. Попробуйте позже.")
        elif form.is_valid():
            try:
                request_code(form.cleaned_data["phone"], _client_ip(request))
            except OTPError as exc:
                form.add_error(None, str(exc))
            else:
                request.session["otp_phone"] = form.cleaned_data["phone"]
                return redirect("accounts:verify")
    return render(request, "accounts/login.html", {"form": form, "sms_available": available})


@never_cache
@require_http_methods(["GET", "POST"])
def login_verify(request):
    if request.user.is_authenticated:
        return redirect("accounts:cabinet")
    phone = request.session.get("otp_phone")
    if not phone:
        return redirect("accounts:login")
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = verify_code(phone, form.cleaned_data["code"])
        except OTPInvalid:
            form.add_error(None, "Неверный или истёкший код.")
        else:
            del request.session["otp_phone"]
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect(request.session.pop("otp_next", None) or "accounts:cabinet")
    return render(request, "accounts/verify.html", {"form": form, "phone": phone})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("web:home")


@never_cache
@login_required
def cabinet(request):
    if request.user.is_staff:
        return redirect("admin:index")
    tickets = Ticket.objects.filter(customer=request.user).select_related("product")[:10]
    return render(request, "accounts/cabinet.html", {"tickets": tickets})
