from django import forms
from django.core.exceptions import ValidationError

from .phones import normalize_by_mobile


class PhoneForm(forms.Form):
    phone = forms.CharField(label="Номер телефона", max_length=32)

    def clean_phone(self):
        try:
            return normalize_by_mobile(self.cleaned_data["phone"])
        except ValidationError as exc:
            raise forms.ValidationError("Введите действующий мобильный номер Беларуси.") from exc


class CodeForm(forms.Form):
    code = forms.CharField(label="Код из SMS", min_length=6, max_length=6)

    def clean_code(self):
        code = self.cleaned_data["code"]
        if not code.isascii() or not code.isdigit():
            raise forms.ValidationError("Введите шесть цифр из SMS.")
        return code
