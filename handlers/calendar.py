import asyncio
from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

from keyboards.calendar_kb import calendar_kb, day_calendar_kb
from keyboards import main_menu_kb
from database import get_events_by_date, has_user_rsvped, save_rsvp, get_connection

router = Router()


class RSVPForm(StatesGroup):
    event_id = State()
    full_name = State()
    birth_date = State()


@router.message(F.text == "📅 Календарь")
async def show_calendar(message: Message):
    await message.answer(
        "📅 Выберите дату:",
        reply_markup=await calendar_kb()
    )


@router.callback_query(F.data.startswith("month:"))
async def change_month(callback: CallbackQuery):
    year_month = callback.data.split(":")[1]
    year, month = map(int, year_month.split("-"))

    await callback.message.edit_text(
        "📅 Выберите дату:",
        reply_markup=await calendar_kb(year, month)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("day:"))
async def show_day_events(callback: CallbackQuery, state: FSMContext):
    date_str = callback.data.split(":")[1]
    events = await get_events_by_date(date_str)

    if not events:
        await callback.message.edit_text(
            f"📅 Мероприятия на {date_str}\n\n"
            "Пока нет запланированных событий.\n\n"
            "Организаторы могут добавить мероприятие через кнопку 'Я организатор'",
            reply_markup=day_calendar_kb(date_str)
        )
        await callback.answer()
        return

    text = f"📅 Мероприятия на {date_str}:\n\n"
    kb = InlineKeyboardBuilder()

    for event in events:
        text += f"🎯 <b>{event['title']}</b>\n"
        text += f"🕒 {event['event_time']}\n"
        text += f"📍 {event['location']}\n"
        if event['description']:
            text += f"📝 {event['description']}\n"
        text += "\n"

        rsvped = await has_user_rsvped(event['id'], callback.from_user.id)

        if rsvped:
            kb.button(text=f"✅ Вы уже записаны: {event['title'][:20]}", callback_data=f"rsvp_info:{event['id']}")
        else:
            kb.button(text=f"🙋 Я пойду: {event['title'][:20]}", callback_data=f"rsvp_start:{event['id']}")

    kb.button(text="⬅️ Назад к календарю", callback_data="back_to_calendar")
    kb.adjust(1)

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "back_to_calendar")
async def back_to_calendar(callback: CallbackQuery):
    await callback.message.edit_text(
        "📅 Выберите дату:",
        reply_markup=await calendar_kb()
    )
    await callback.answer()


@router.callback_query(F.data == "ignore")
async def ignore_callback(callback: CallbackQuery):
    await callback.answer()


# ========== РЕГИСТРАЦИЯ НА МЕРОПРИЯТИЕ ==========

@router.callback_query(F.data.startswith("rsvp_start:"))
async def start_rsvp(callback: CallbackQuery, state: FSMContext):
    event_id = int(callback.data.split(":")[1])
    await state.update_data(event_id=event_id)
    await state.set_state(RSVPForm.full_name)

    await callback.message.answer(
        "📝 Регистрация на мероприятие\n\n"
        "Введите ваше ФИО полностью:\n"
        "Например: <i>Иванов Иван Иванович</i>",
        parse_mode="HTML"
    )
    await callback.answer()


# Кнопки главного меню, которые должны прерывать форму
MENU_BUTTONS = {"📅 Календарь", "📊 Опросы", "✅ Пройденные мной опросы", "👤 Я организатор", "🔙 Назад в меню"}


@router.message(RSVPForm.full_name)
async def rsvp_full_name(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer(
            "Регистрация отменена. Вы вернулись в главное меню.",
            reply_markup=main_menu_kb()
        )
        return

    await state.update_data(full_name=message.text)
    await state.set_state(RSVPForm.birth_date)
    await message.answer(
        "📅 Введите вашу дату рождения в формате ДД.ММ.ГГГГ:\n"
        "Например: <i>15.05.1995</i>",
        parse_mode="HTML"
    )


@router.message(RSVPForm.birth_date)
async def rsvp_birth_date(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer(
            "Регистрация отменена. Вы вернулись в главное меню.",
            reply_markup=main_menu_kb()
        )
        return

    data = await state.get_data()
    event_id = data['event_id']
    full_name = data['full_name']
    birth_date = message.text

    # Валидация даты
    if len(birth_date) != 10 or birth_date[2] != '.' or birth_date[5] != '.':
        await message.answer(
            "⚠️ Неверный формат даты. Используйте ДД.ММ.ГГГГ\n"
            "Например: 15.05.1995\n\n"
            "Или нажмите любую кнопку меню, чтобы отменить регистрацию."
        )
        return

    success = await save_rsvp(event_id, message.from_user.id, full_name, birth_date)

    if success:
        await message.answer(
            f"✅ Вы успешно зарегистрированы!\n\n"
            f"👤 ФИО: {full_name}\n"
            f"📅 Дата рождения: {birth_date}\n\n"
            f"Ждём вас на мероприятии!",
            reply_markup=main_menu_kb()
        )
    else:
        await message.answer(
            "⚠️ Вы уже зарегистрированы на это мероприятие.",
            reply_markup=main_menu_kb()
        )

    await state.clear()