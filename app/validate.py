"""Серверная проверка корректности данных, введённых на web-странице.

Проверка выполняется до обращения к СУБД; бизнес-правила, зависящие от данных
(пересечение броней, вместимость, задолженность), дополнительно проверяются
хранимыми функциями PostgreSQL.
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁёÄÖÜäöüß][A-Za-zА-Яа-яЁёÄÖÜäöüß' .-]*$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ValidationError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


class Validator:
    def __init__(self, req):
        self.req = req
        self.errors = {}
        self.data = {}

    def _raw(self, name):
        return self.req.get(name)

    def _put(self, name, value):
        self.data[name] = value
        return value

    def error(self, name, message):
        self.errors.setdefault(name, message)

    def check(self, condition, name, message):
        if not condition:
            self.error(name, message)
        return condition

    def string(self, name, label, required=True, max_len=100, min_len=1, pattern=None, pattern_msg=None):
        v = self._raw(name)
        if not v:
            if required:
                self.error(name, f"Поле «{label}» обязательно")
            return self._put(name, None)
        if len(v) < min_len or len(v) > max_len:
            self.error(name, f"Поле «{label}»: длина от {min_len} до {max_len} символов")
        elif pattern and not re.fullmatch(pattern, v):
            self.error(name, pattern_msg or f"Поле «{label}» заполнено некорректно")
        return self._put(name, v)

    def person_name(self, name, label, required=True):
        return self.string(name, label, required, max_len=60, pattern=NAME_RE.pattern,
                           pattern_msg=f"Поле «{label}» может содержать только буквы, пробел, дефис и апостроф")

    def integer(self, name, label, required=True, min_value=None, max_value=None):
        v = self._raw(name)
        if not v:
            if required:
                self.error(name, f"Поле «{label}» обязательно")
            return self._put(name, None)
        if not re.fullmatch(r"-?\d{1,9}", v):
            self.error(name, f"Поле «{label}» должно быть целым числом")
            return self._put(name, None)
        n = int(v)
        if (min_value is not None and n < min_value) or (max_value is not None and n > max_value):
            self.error(name, f"Поле «{label}»: допустимо от {min_value} до {max_value}")
        return self._put(name, n)

    def decimal(self, name, label, required=True, min_value=None, max_value=None):
        v = self._raw(name).replace(",", ".").replace(" ", "")
        if not v:
            if required:
                self.error(name, f"Поле «{label}» обязательно")
            return self._put(name, None)
        try:
            d = Decimal(v)
            if not d.is_finite() or d.as_tuple().exponent < -2:
                raise InvalidOperation
        except InvalidOperation:
            self.error(name, f"Поле «{label}» должно быть числом с не более чем двумя знаками после запятой")
            return self._put(name, None)
        if (min_value is not None and d < min_value) or (max_value is not None and d > max_value):
            self.error(name, f"Поле «{label}»: допустимо от {min_value} до {max_value}")
        return self._put(name, d)

    def date(self, name, label, required=True, min_value=None, max_value=None):
        v = self._raw(name)
        if not v:
            if required:
                self.error(name, f"Поле «{label}» обязательно")
            return self._put(name, None)
        try:
            d = date.fromisoformat(v)
        except ValueError:
            self.error(name, f"Поле «{label}»: ожидается дата в формате ГГГГ-ММ-ДД")
            return self._put(name, None)
        if min_value and d < min_value:
            self.error(name, f"Поле «{label}»: дата не ранее {min_value:%d.%m.%Y}")
        if max_value and d > max_value:
            self.error(name, f"Поле «{label}»: дата не позднее {max_value:%d.%m.%Y}")
        return self._put(name, d)

    def choice(self, name, label, options, required=True):
        v = self._raw(name)
        if not v:
            if required:
                self.error(name, f"Выберите значение поля «{label}»")
            return self._put(name, None)
        if v not in options:
            self.error(name, f"Недопустимое значение поля «{label}»")
            return self._put(name, None)
        return self._put(name, v)

    def phone(self, name, label="Телефон", required=True):
        v = self._raw(name)
        if not v:
            if required:
                self.error(name, f"Поле «{label}» обязательно")
            return self._put(name, None)
        digits = re.sub(r"[\s()\-]", "", v)
        if digits.startswith("8") and len(digits) == 11:
            digits = "+7" + digits[1:]
        if not re.fullmatch(r"\+\d{10,15}", digits):
            self.error(name, f"Поле «{label}»: формат +7XXXXXXXXXX (10–15 цифр)")
        return self._put(name, digits)

    def email(self, name, label="E-mail", required=False):
        v = self._raw(name)
        if not v:
            if required:
                self.error(name, f"Поле «{label}» обязательно")
            return self._put(name, None)
        if len(v) > 120 or not EMAIL_RE.fullmatch(v):
            self.error(name, f"Поле «{label}» заполнено некорректно")
        return self._put(name, v)

    def done(self):
        if self.errors:
            raise ValidationError(self.errors)
        return self.data
