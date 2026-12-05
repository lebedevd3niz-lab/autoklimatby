import uuid

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.web.views import public_products

from .forms import NewTicketForm, ReplyForm
from .models import Ticket, TicketMessage
from .services import create_ticket, reply_to_ticket


def _customer_only(request):
    if request.user.is_staff:
        raise Http404


@never_cache
@login_required
def ticket_list(request):
    _customer_only(request)
    tickets = Ticket.objects.filter(customer=request.user).select_related("product")
    return render(request, "tickets/list.html", {"tickets": tickets})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def ticket_new(request):
    _customer_only(request)
    product = None
    product_id = request.GET.get("product")
    if product_id:
        try:
            parsed_id = uuid.UUID(product_id)
        except ValueError as exc:
            raise Http404 from exc
        product = get_object_or_404(public_products(), pk=parsed_id)
    form = NewTicketForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            ticket = create_ticket(customer=request.user, product=product, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return redirect("tickets:detail", public_id=ticket.public_id)
    return render(request, "tickets/new.html", {"form": form, "product": product})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def ticket_detail(request, public_id):
    _customer_only(request)
    ticket = get_object_or_404(
        Ticket.objects.filter(customer=request.user)
        .select_related("product")
        .prefetch_related(
            Prefetch("messages", queryset=TicketMessage.objects.select_related("sender"))
        ),
        public_id=public_id,
    )
    if request.method == "POST" and ticket.status == Ticket.Status.CLOSED:
        return HttpResponseNotAllowed(["GET"])
    form = ReplyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            reply_to_ticket(ticket_id=ticket.pk, actor=request.user, body=form.cleaned_data["body"])
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return redirect("tickets:detail", public_id=ticket.public_id)
    unread = [m.pk for m in ticket.messages.all() if m.sender.is_staff and not m.customer_read_at]
    if unread:
        from django.utils import timezone

        TicketMessage.objects.filter(pk__in=unread).update(customer_read_at=timezone.now())
    return render(request, "tickets/detail.html", {"ticket": ticket, "form": form})
