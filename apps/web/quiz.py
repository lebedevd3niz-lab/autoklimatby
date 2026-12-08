"""A preliminary equipment guide. Answers are not saved or sent anywhere."""

from django import forms


class EquipmentQuizForm(forms.Form):
    purpose = forms.ChoiceField(
        label="Что нужно решить в первую очередь?",
        choices=(
            ("cooling", "Охлаждение салона"),
            ("cabin_heat", "Обогрев салона"),
            ("engine_heat", "Подогрев двигателя"),
        ),
        widget=forms.RadioSelect,
    )
    vehicle = forms.ChoiceField(
        label="Для какого транспорта подбираете решение?",
        choices=(
            ("car", "Легковой автомобиль"),
            ("van", "Микроавтобус или фургон"),
            ("truck", "Грузовик или автобус"),
            ("special", "Спецтехника"),
        ),
        widget=forms.RadioSelect,
    )
    power = forms.ChoiceField(
        label="Какое питание доступно?",
        choices=(("12v", "12 В"), ("24v", "24 В"), ("220v", "220 В"), ("unknown", "Не знаю")),
        widget=forms.RadioSelect,
    )
    engine_off = forms.ChoiceField(
        label="Оборудование должно работать при выключенном двигателе?",
        choices=(("yes", "Да"), ("no", "Нет"), ("unknown", "Не знаю")),
        widget=forms.RadioSelect,
    )
    use_case = forms.ChoiceField(
        label="Когда оборудование нужнее всего?",
        choices=(
            ("parking", "На стоянке"),
            ("driving", "В поездке"),
            ("both", "И на стоянке, и в поездке"),
        ),
        widget=forms.RadioSelect,
    )
    system = forms.ChoiceField(
        label="Есть ли уже система отопления или кондиционирования?",
        choices=(
            ("yes", "Да, нужно проверить или дополнить"),
            ("no", "Нет, нужна установка"),
            ("unknown", "Не уверен"),
        ),
        widget=forms.RadioSelect,
    )
    priority = forms.ChoiceField(
        label="Что для вас важнее при выборе?",
        choices=(
            ("comfort", "Комфорт в салоне"),
            ("power", "Производительность"),
            ("simple", "Простота обслуживания"),
        ),
        widget=forms.RadioSelect,
    )
    installation = forms.ChoiceField(
        label="Понадобится установка в сервисе?",
        choices=(("yes", "Да"), ("no", "Нет"), ("unknown", "Пока не знаю")),
        widget=forms.RadioSelect,
    )


def recommend_equipment(answers):
    """Return a category suggestion, not a compatibility guarantee."""
    purpose = answers["purpose"]
    notes = []
    if answers["vehicle"] in ("truck", "special"):
        notes.append(
            "Для этого транспорта проверьте место установки и нужную производительность."
        )
    if answers["power"] in ("12v", "24v"):
        notes.append(
            f"Перед заказом подтвердите совместимость с бортовой сетью {answers['power'].upper()}."
        )
    elif answers["power"] == "unknown":
        notes.append("Перед заказом выясните напряжение бортовой сети.")
    if answers["engine_off"] == "yes" or answers["use_case"] in ("parking", "both"):
        notes.append("Для работы на стоянке проверьте автономность и расход энергии.")
    if answers["system"] == "yes":
        notes.append(
            "Если система уже установлена, начните с диагностики перед заменой оборудования."
        )
    if answers["priority"] == "power":
        notes.append("Необходимую мощность подбирают под объём и условия эксплуатации транспорта.")
    elif answers["priority"] == "simple":
        notes.append(
            "Уточните доступность обслуживания и расходных материалов для выбранной модели."
        )
    if answers["installation"] != "no":
        notes.append("Обсудите установку с сервисом до покупки оборудования.")
    if purpose == "cooling":
        return {
            "title": "Автокондиционирование",
            "explanation": (
                "Начните с проверки автомобиля и подбора системы под его конструкцию. "
                "В открытой карточке компании нет перечня конкретных моделей кондиционеров."
            ),
            "category_slugs": ("avtokonditsionery",),
            "notes": notes,
        }
    if purpose == "engine_heat" and answers["power"] == "220v":
        return {
            "title": "Предпусковой подогреватель 220 В",
            "explanation": (
                "Для подогрева двигателя при доступной сети 220 В посмотрите "
                "предпусковые подогреватели. Совместимость с автомобилем нужно проверить."
            ),
            "category_slugs": ("predpuskovye-podogrevateli",),
            "notes": notes,
        }
    if purpose == "engine_heat":
        return {
            "title": "Жидкостный отопитель",
            "explanation": (
                "Для предпускового подогрева двигателя посмотрите жидкостные отопители. "
                "Напряжение и монтаж нужно уточнить по автомобилю."
            ),
            "category_slugs": ("zhidkostnye-otopiteli",),
            "notes": notes,
        }
    return {
        "title": "Воздушный отопитель",
        "explanation": (
            "Для обогрева салона посмотрите воздушные отопители. "
            "Напряжение, мощность и совместимость нужно уточнить по автомобилю."
        ),
        "category_slugs": ("avtonomnye-otopiteli",),
        "notes": notes,
    }
