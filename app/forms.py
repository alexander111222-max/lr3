"""Общие формы: карточка гостя (используется при бронировании и в разделе «Гости»)."""
from datetime import date

from . import html, labels

GUEST_SAVE_SQL = "SELECT fn_guest_save(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) AS guest_id"


def guest_fields(g=None, errors=None, required=True):
    g = g or {}
    f = lambda label, ctrl, name: html.field(label, ctrl, name, errors)
    today = date.today()
    return (
        '<fieldset class="guest-card"><legend>Карточка гостя</legend>'
        + f("Фамилия", html.input_("last_name", g.get("last_name"), maxlength=60, required=required), "last_name")
        + f("Имя", html.input_("first_name", g.get("first_name"), maxlength=60, required=required), "first_name")
        + f("Отчество", html.input_("middle_name", g.get("middle_name"), maxlength=60), "middle_name")
        + f("Дата рождения", html.input_("birth_date", g.get("birth_date"), "date", required=required,
                                         max=today.isoformat()), "birth_date")
        + f("Тип документа", html.select("doc_type", labels.DOC_TYPE, g.get("doc_type") or "passport_rf"), "doc_type")
        + f("Серия и номер", html.input_("doc_number", g.get("doc_number"), maxlength=20, required=required,
                                         placeholder="4010 123456"), "doc_number")
        + f("Кем выдан", html.input_("doc_issued_by", g.get("doc_issued_by"), maxlength=200), "doc_issued_by")
        + f("Дата выдачи", html.input_("doc_issue_date", g.get("doc_issue_date"), "date",
                                       max=today.isoformat()), "doc_issue_date")
        + f("Телефон", html.input_("phone", g.get("phone"), "tel", maxlength=20, required=required,
                                   placeholder="+79111234567"), "phone")
        + f("E-mail", html.input_("email", g.get("email"), "email", maxlength=120), "email")
        + f("Статус лояльности", html.select("loyalty", labels.LOYALTY, g.get("loyalty") or "regular"), "loyalty")
        + "</fieldset>"
    )


def parse_guest(v):
    """Проверка полей карточки гостя; возвращает параметры для fn_guest_save (без guest_id)."""
    today = date.today()
    last = v.person_name("last_name", "Фамилия")
    first = v.person_name("first_name", "Имя")
    middle = v.person_name("middle_name", "Отчество", required=False)
    birth = v.date("birth_date", "Дата рождения", min_value=date(1900, 1, 2), max_value=today)
    doc_type = v.choice("doc_type", "Тип документа", labels.DOC_TYPE)
    doc_number = v.string("doc_number", "Серия и номер", max_len=20, min_len=5,
                          pattern=r"[0-9A-Za-zА-Яа-я \-]+", pattern_msg="Номер документа: буквы, цифры, пробел, дефис")
    if doc_type == "passport_rf" and doc_number:
        v.check(len(doc_number.replace(" ", "")) == 10 and doc_number.replace(" ", "").isdigit(),
                "doc_number", "Паспорт РФ: 10 цифр (серия 4 + номер 6), например 4010 123456")
    issued_by = v.string("doc_issued_by", "Кем выдан", required=False, max_len=200)
    issue_date = v.date("doc_issue_date", "Дата выдачи", required=False, max_value=today)
    if birth and issue_date:
        v.check(issue_date > birth, "doc_issue_date", "Дата выдачи документа должна быть позже даты рождения")
    phone = v.phone("phone")
    email = v.email("email")
    loyalty = v.choice("loyalty", "Статус лояльности", labels.LOYALTY)
    return [last, first, middle, birth, doc_type, doc_number, issued_by, issue_date, phone, email, loyalty]


def report_period(req):
    """Период отчёта (параметры from/to, по умолчанию — последние 30 дней)."""
    from datetime import timedelta
    from .validate import Validator
    today = date.today()
    v = Validator(req)
    d1 = v.date("from", "С", required=False, min_value=date(2020, 1, 1), max_value=today + timedelta(days=730))
    d2 = v.date("to", "По", required=False, min_value=date(2020, 1, 1), max_value=today + timedelta(days=730))
    d1, d2 = d1 or today - timedelta(days=30), d2 or today
    v.check(d2 >= d1, "to", "Дата окончания периода раньше даты начала")
    v.check((d2 - d1).days <= 366, "to", "Период отчёта — не более одного года")
    return d1, d2, v
