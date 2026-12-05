from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse

from .forms import ReplyForm, TicketStatusForm
from .models import Ticket, TicketMessage
from .services import can_manage_tickets, reply_to_ticket, set_ticket_status


class TicketMessageInline(admin.TabularInline):
    model = TicketMessage
    extra = 0
    can_delete = False
    fields = ("sender", "body", "created_at")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("number", "subject", "customer", "status", "created_at", "updated_at")
    list_filter = ("status", "created_at")
    search_fields = ("subject", "customer__phone", "product__sku")
    readonly_fields = (
        "public_id",
        "customer",
        "subject",
        "product",
        "status",
        "created_at",
        "updated_at",
        "closed_at",
    )
    fields = readonly_fields
    inlines = (TicketMessageInline,)
    change_form_template = "admin/tickets/ticket/change_form.html"
    list_select_related = ("customer", "product")

    def has_module_permission(self, request):
        return can_manage_tickets(request.user)

    def has_view_permission(self, request, obj=None):
        return can_manage_tickets(request.user)

    def has_change_permission(self, request, obj=None):
        return can_manage_tickets(request.user)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        custom = [
            path(
                "<int:ticket_id>/reply/",
                self.admin_site.admin_view(self.reply_view),
                name="tickets_ticket_reply",
            ),
            path(
                "<int:ticket_id>/status/",
                self.admin_site.admin_view(self.status_view),
                name="tickets_ticket_status",
            ),
        ]
        return custom + super().get_urls()

    def _ticket(self, request, ticket_id):
        if not self.has_change_permission(request):
            raise Http404
        return get_object_or_404(Ticket.objects.select_related("customer", "product"), pk=ticket_id)

    def reply_view(self, request, ticket_id):
        ticket = self._ticket(request, ticket_id)
        form = ReplyForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            reply_to_ticket(ticket_id=ticket.pk, actor=request.user, body=form.cleaned_data["body"])
            messages.success(request, "Ответ сохранён и доступен клиенту в кабинете.")
            return redirect(reverse("admin:tickets_ticket_change", args=[ticket.pk]))
        return render(
            request,
            "admin/tickets/ticket/reply.html",
            {
                **self.admin_site.each_context(request),
                "title": f"Ответить на {ticket.number}",
                "ticket": ticket,
                "form": form,
            },
        )

    def status_view(self, request, ticket_id):
        ticket = self._ticket(request, ticket_id)
        form = TicketStatusForm(request.POST or None, initial={"status": ticket.status})
        if request.method == "POST" and form.is_valid():
            try:
                set_ticket_status(
                    ticket_id=ticket.pk, actor=request.user, status=form.cleaned_data["status"]
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Статус обращения обновлён.")
                return redirect(reverse("admin:tickets_ticket_change", args=[ticket.pk]))
        return render(
            request,
            "admin/tickets/ticket/status.html",
            {
                **self.admin_site.each_context(request),
                "title": f"Статус {ticket.number}",
                "ticket": ticket,
                "form": form,
            },
        )
