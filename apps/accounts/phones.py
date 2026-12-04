"""One normalization rule for every customer and employee phone number."""

import phonenumbers
from django.core.exceptions import ValidationError
from phonenumbers import PhoneNumberFormat, PhoneNumberType


def normalize_by_mobile(value: str) -> str:
    try:
        parsed = phonenumbers.parse(value, "BY")
    except phonenumbers.NumberParseException as exc:
        raise ValidationError("Введите мобильный номер Беларуси.") from exc
    if not phonenumbers.is_valid_number_for_region(parsed, "BY"):
        raise ValidationError("Введите мобильный номер Беларуси.")
    if phonenumbers.number_type(parsed) != PhoneNumberType.MOBILE:
        raise ValidationError("Нужен мобильный номер Беларуси.")
    return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
