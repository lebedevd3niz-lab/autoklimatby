from django import forms

from .models import Ticket


class NewTicketForm(forms.Form):
    subject = forms.CharField(label="Тема", max_length=200)
    body = forms.CharField(label="Сообщение", max_length=4000, widget=forms.Textarea)

    def clean_subject(self):
        value = self.cleaned_data["subject"].strip()
        if not value:
            raise forms.ValidationError("Введите тему обращения.")
        return value

    def clean_body(self):
        value = self.cleaned_data["body"].strip()
        if not value:
            raise forms.ValidationError("Введите сообщение.")
        return value


class ReplyForm(forms.Form):
    body = forms.CharField(label="Ответ", max_length=4000, widget=forms.Textarea)

    def clean_body(self):
        value = self.cleaned_data["body"].strip()
        if not value:
            raise forms.ValidationError("Введите ответ.")
        return value


class TicketStatusForm(forms.Form):
    status = forms.ChoiceField(label="Статус", choices=Ticket.Status.choices)
