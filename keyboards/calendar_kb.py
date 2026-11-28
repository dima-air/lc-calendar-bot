from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from datetime import date
import calendar

from aiogram.utils.keyboard import InlineKeyboardBuilder

from database import get_events_by_month


async def calendar_kb(year: int = None, month: int = None) -> InlineKeyboardMarkup:
    if year is None or month is None:
        today = date.today()
        year, month = today.year, today.month

    month_names = [
        "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
        "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
    ]
    month_name = month_names[month - 1]

    # Получаем даты с мероприятиями из БД
    event_dates = await get_events_by_month(year, month)

    # Дни месяца
    cal = calendar.Calendar(firstweekday=0)
    month_days = cal.monthdayscalendar(year, month)

    # Навигация по месяцам
    prev_month = month - 1 if month > 1 else 12
    prev_year = year if month > 1 else year - 1
    next_month = month + 1 if month < 12 else 1
    next_year = year if month < 12 else year + 1

    # Строим клавиатуру вручную по рядам
    rows = []

    # Ряд 1: Месяц с кнопкой назад + Год по центру + Кнопка вперёд
    rows.append([
        InlineKeyboardButton(text=f"⬅️", callback_data=f"month:{prev_year}-{prev_month:02d}"),
        InlineKeyboardButton(text=f"{year}", callback_data="ignore"),
        InlineKeyboardButton(text="➡️", callback_data=f"month:{next_year}-{next_month:02d}")
    ])

    # Ряд 2: Дни недели (Пн-Вс)
    days_of_week = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    rows.append([InlineKeyboardButton(text=day, callback_data="ignore") for day in days_of_week])

    # Ряды 3+: Дни месяца
    for week in month_days:
        row = []
        for day in week:
            if day == 0:
                # Пустая ячейка для дней до начала месяца
                row.append(InlineKeyboardButton(text="·", callback_data="ignore"))
            else:
                date_key = f"{year}-{month:02d}-{day:02d}"
                if date_key in event_dates:
                    row.append(InlineKeyboardButton(text=f"🔴{day}", callback_data=f"day:{date_key}"))
                else:
                    row.append(InlineKeyboardButton(text=str(day), callback_data=f"day:{date_key}"))
        rows.append(row)

    # Последний ряд: название текущего месяца (кнопка "Сегодня")
    rows.append([
        InlineKeyboardButton(text=month_name, callback_data=f"month:{date.today().year}-{date.today().month:02d}")
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def day_calendar_kb(date_str: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад к календарю", callback_data="back_to_calendar")
    return kb.as_markup()