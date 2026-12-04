"""Interactive owner creation; passwords never appear in flags or logs."""

import getpass

from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.phones import normalize_by_mobile


class Command(BaseCommand):
    help = "Безопасно создать владельца с интерактивным вводом пароля."

    def handle(self, *args, **options):
        try:
            phone = normalize_by_mobile(input("Мобильный телефон владельца: ").strip())
        except ValidationError as exc:
            raise CommandError("Некорректный мобильный номер.") from exc
        if User.objects.filter(phone=phone).exists():
            raise CommandError("Пользователь с этим номером уже существует.")
        password = getpass.getpass("Пароль: ")
        confirmation = getpass.getpass("Повторите пароль: ")
        if password != confirmation:
            raise CommandError("Пароли не совпадают.")
        try:
            validate_password(password)
        except ValidationError as exc:
            raise CommandError("Пароль не прошёл проверку надёжности.") from exc
        user = User.objects.create_superuser(phone=phone, password=password)
        group, _ = Group.objects.get_or_create(name="OWNER")
        user.groups.add(group)
        self.stdout.write(self.style.SUCCESS("Владелец создан."))
