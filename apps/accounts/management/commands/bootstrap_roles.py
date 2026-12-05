"""Create role groups and their least-privilege model permissions idempotently."""

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Создать или обновить группы OWNER и MANAGER."

    def handle(self, *args, **options):
        roles = {
            "OWNER": {
                "catalog": {"category", "product", "productimage"},
                "tickets": {"ticket", "ticketmessage"},
                "accounts": {"user"},
            },
            "MANAGER": {
                "catalog": {"category", "product", "productimage"},
                "tickets": {"ticket", "ticketmessage"},
            },
        }
        for name, models in roles.items():
            group, _ = Group.objects.get_or_create(name=name)
            permissions = Permission.objects.filter(
                content_type__app_label__in=models.keys(),
                content_type__model__in=set().union(*models.values()),
            )
            selected = [
                permission
                for permission in permissions
                if permission.content_type.model in models[permission.content_type.app_label]
            ]
            selected.extend(
                Permission.objects.filter(
                    content_type__app_label="catalog",
                    content_type__model="catalogimportreport",
                    codename="view_catalogimportreport",
                )
            )
            group.permissions.set(selected)
            self.stdout.write(self.style.SUCCESS(f"{name}: {len(selected)} разрешений"))
