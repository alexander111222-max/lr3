"""Русские наименования значений перечислимых типов БД (словарь данных ЛР1, табл. 2)."""

ROOM_STATUS = {
    "free": "Свободен", "reserved": "Забронирован", "occupied": "Занят",
    "dirty": "Требует уборки", "cleaning": "Уборка", "out_of_order": "Вне эксплуатации",
}
BOOKING_STATUS = {
    "created": "Создана", "confirmed": "Подтверждена", "checked_in": "Заселено",
    "completed": "Завершена", "cancelled": "Отменена", "annulled": "Аннулирована",
}
CHANNEL = {"phone": "Телефон", "front_desk": "Стойка приёма", "website": "Сайт", "aggregator": "Агрегатор"}
LOYALTY = {"regular": "Обычный", "frequent": "Постоянный (−10%)", "corporate": "Корпоративный (−5%)"}
DOC_TYPE = {"passport_rf": "Паспорт РФ", "foreign_passport": "Заграничный/иностранный паспорт", "other": "Иной документ"}
PAYMENT_METHOD = {"cash": "Наличные", "card": "Банковская карта", "online": "Онлайн", "bank_transfer": "Безналичный"}
CLEANING_TYPE = {"daily": "Текущая", "checkout": "Выездная", "general": "Генеральная"}
TASK_STATUS = {"new": "Новое", "in_progress": "В работе", "done": "Выполнено"}
INVOICE_STATUS = {"open": "Открыт", "closed": "Закрыт", "annulled": "Аннулирован"}
ITEM_KIND = {"accommodation": "Проживание", "surcharge": "Доплата", "service": "Услуга", "penalty": "Удержание",
             "minibar": "Мини-бар"}
ROLE = {"receptionist": "Администратор приёма", "maid": "Горничная", "engineer": "Инженер",
        "manager": "Менеджер", "sysadmin": "Администратор системы"}
REQUEST_STATUS = {"new": "Новая", "in_progress": "В работе", "done": "Выполнена", "rejected": "Отклонена"}
PRIORITY = {"low": "Низкий", "normal": "Обычный", "high": "Высокий", "urgent": "Срочно"}
REVIEW_STATUS = {"pending": "На модерации", "published": "Опубликован", "rejected": "Отклонён"}
LF_STATUS = {"stored": "На хранении", "returned": "Возвращено", "disposed": "Утилизировано"}
MAIL_STATUS = {"queued": "В очереди", "sent": "Отправлено", "failed": "Ошибка"}
