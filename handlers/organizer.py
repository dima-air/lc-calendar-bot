import asyncio

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import ADMIN_IDS
from database import get_user_role, create_poll
from keyboards import main_menu_kb

MENU_BUTTONS = {"📅 Календарь", "📊 Опросы", "✅ Пройденные мной опросы", "👤 Я организатор", "🔙 Назад в меню", "👥 Участники мероприятия", "🗑 Удалить опрос", "🗑 Удалить мероприятие", "📊 Создать опрос", "➕ Добавить мероприятие", "📊 Результаты опросов"}
router = Router()


# ========== Формы создания мероприятия ==========

class EventForm(StatesGroup):
    title = State()
    date = State()
    time = State()
    location = State()
    description = State()


# ========== Формы создания опроса ==========

class PollForm(StatesGroup):
    title = State()
    question = State()
    question_type = State()
    options = State()
    add_more = State()


# ========== Меню организатора ==========

@router.message(F.text == "👤 Я организатор")
async def organizer_menu(message: Message):
    role = await get_user_role(message.from_user.id)

    if role == 'user':
        await message.answer(
            "🔐 Эта функция доступна только организаторам.\n\n"
            "Если вы вице-президент или тимлидер, обратитесь к администратору бота "
            "для назначения роли."
        )
        return

    await message.answer(
        "👤 Панель организатора\n\nВыберите действие:",
        reply_markup=organizer_menu_kb()
    )

def organizer_menu_kb():
    from aiogram.types import ReplyKeyboardMarkup, KeyboardButton
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="➕ Добавить мероприятие")],
            [KeyboardButton(text="📊 Создать опрос")],
            [KeyboardButton(text="👥 Участники мероприятия")],
            [KeyboardButton(text="📊 Результаты опросов")],
            [KeyboardButton(text="🗑 Удалить мероприятие")],
            [KeyboardButton(text="🗑 Удалить опрос")],
            [KeyboardButton(text="🔙 Назад в меню")],
        ],
        resize_keyboard=True
    )


# ========== Создание мероприятия ==========

@router.message(F.text == "➕ Добавить мероприятие")
async def add_event_start(message: Message, state: FSMContext):
    role = await get_user_role(message.from_user.id)
    if role == 'user':
        await message.answer("⛔️ У вас нет прав для создания мероприятий")
        return

    await state.set_state(EventForm.title)
    await message.answer("Введите название мероприятия:")


@router.message(EventForm.title)
async def event_title(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return
    await state.update_data(title=message.text)
    await state.set_state(EventForm.date)
    await message.answer(
        "Введите дату мероприятия в формате ДД.ММ.ГГГГ\n"
        "Например: 15.11.2026"
    )


@router.message(EventForm.date)
async def event_date(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return

    await state.update_data(date=message.text)
    await state.set_state(EventForm.time)
    await message.answer(
        "Введите время мероприятия в формате ЧЧ:ММ\n"
        "Например: 18:30"
    )


@router.message(EventForm.time)
async def event_time(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return

    await state.update_data(time=message.text)
    await state.set_state(EventForm.location)
    await message.answer(
        "Введите место проведения (или напишите 'Онлайн'):"
    )


@router.message(EventForm.location)
async def event_location(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return

    await state.update_data(location=message.text)
    await state.set_state(EventForm.description)
    await message.answer(
        "Введите описание мероприятия (или напишите 'Пропустить'):"
    )


@router.message(EventForm.description)
async def event_description(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return

    from database import add_event

    data = await state.get_data()

    event_id = await add_event(
        title=data['title'],
        description=message.text if message.text != 'Пропустить' else '',
        event_date=data['date'],
        event_time=data['time'],
        location=data['location'],
        organizer_id=message.from_user.id
    )

    await message.answer(
        f"✅ Мероприятие создано! (ID: {event_id})\n\n"
        f"📌 Название: {data['title']}\n"
        f"📅 Дата: {data['date']}\n"
        f"🕒 Время: {data['time']}\n"
        f"📍 Место: {data['location']}\n"
        f"📝 Описание: {message.text if message.text != 'Пропустить' else 'Нет описания'}",
        reply_markup=main_menu_kb()
    )
    await state.clear()


# ========== Создание опроса (НЕСКОЛЬКО ВОПРОСОВ) ==========

@router.message(F.text == "📊 Создать опрос")
async def create_poll_start(message: Message, state: FSMContext):
    role = await get_user_role(message.from_user.id)
    if role == 'user':
        await message.answer("⛔️ У вас нет прав для создания опросов")
        return

    # Инициализируем список вопросов
    await state.update_data(questions=[])
    await state.set_state(PollForm.title)
    await message.answer(
        "📝 Введите название опроса.\n"
        "Например: <i>Обратная связь по мероприятию</i>",
        parse_mode="HTML"
    )


@router.message(PollForm.title)
async def poll_title(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return

    await state.update_data(title=message.text)
    await state.set_state(PollForm.question)
    await message.answer(
        "❓ Введите первый вопрос:\n"
        "Например: <i>Как вам организация мероприятия?</i>",
        parse_mode="HTML"
    )


@router.message(PollForm.question)
async def poll_question(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return

    await state.update_data(current_question=message.text)
    await state.set_state(PollForm.question_type)

    kb = InlineKeyboardBuilder()
    kb.button(text="🔘 Готовые варианты (кнопки)", callback_data="poll_type:button")
    kb.button(text="✏️ Свободный ответ (текст)", callback_data="poll_type:free_text")
    kb.adjust(1)

    await message.answer(
        "🎛️ Как участники будут отвечать на этот вопрос?",
        reply_markup=kb.as_markup()
    )


@router.message(PollForm.options)
async def poll_options(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return

    options = [opt.strip() for opt in message.text.split(',')]

    if len(options) < 2:
        await message.answer(
            "⚠️ Нужно минимум 2 варианта ответа. Попробуй ещё раз:"
        )
        return

    await state.update_data(current_options=options)
    await _save_current_question(state)
    await _ask_add_more(message, state)


@router.callback_query(F.data.startswith("poll_type:"))
async def poll_type_selected(callback: CallbackQuery, state: FSMContext):
    poll_type = callback.data.split(":")[1]
    await state.update_data(current_type=poll_type)

    if poll_type == 'button':
        # Просим ввести варианты ответов
        await state.set_state(PollForm.options)
        await callback.message.edit_text(
            "📋 Введите варианты ответов через запятую:\n"
            "Например: <i>Отлично, Хорошо, Нормально, Плохо</i>",
            parse_mode="HTML"
        )
    else:
        # Для free_text сразу сохраняем вопрос и показываем кнопки навигации
        await _save_current_question(state)
        data = await state.get_data()
        questions_count = len(data['questions'])

        kb = InlineKeyboardBuilder()
        kb.button(text="➕ Добавить ещё вопрос", callback_data="add_more_question")
        kb.button(text="✅ Завершить создание опроса", callback_data="finish_poll")
        kb.adjust(1)

        # edit_text принимает InlineKeyboardMarkup — это безопасно
        await callback.message.edit_text(
            f"✅ Вопрос добавлен! (Всего вопросов: {questions_count})\n\n"
            f"Что делаем дальше?",
            reply_markup=kb.as_markup()
        )
        await state.set_state(PollForm.add_more)

    await callback.answer()


@router.message(PollForm.options)
async def poll_options(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return
    options = [opt.strip() for opt in message.text.split(',')]

    if len(options) < 2:
        await message.answer("⚠️ Нужно минимум 2 варианта ответа. Попробуй ещё раз:")
        return

    await state.update_data(current_options=options)
    await _save_current_question(state)  # <-- убрали message из аргументов
    await _ask_add_more(message, state)


async def _save_current_question(state: FSMContext):
    """Сохраняет текущий вопрос в список"""
    data = await state.get_data()
    questions = data.get('questions', [])

    new_question = {
        'question': data['current_question'],
        'type': data['current_type']
    }

    if data['current_type'] == 'button':
        new_question['options'] = data['current_options']

    questions.append(new_question)
    await state.update_data(questions=questions)


async def _ask_add_more(message: Message, state: FSMContext):
    data = await state.get_data()
    questions_count = len(data['questions'])

    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить ещё вопрос", callback_data="add_more_question")
    kb.button(text="✅ Завершить создание опроса", callback_data="finish_poll")
    kb.adjust(1)

    await message.answer(
        f"📊 Вопрос добавлен! (Всего вопросов: {questions_count})\n\n"
        f"Что делаем дальше?",
        reply_markup=kb.as_markup()
    )
    await state.set_state(PollForm.add_more)


@router.callback_query(F.data == "add_more_question")
async def add_more_question(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    questions_count = len(data['questions'])

    await state.set_state(PollForm.question)
    await callback.message.edit_text(
        f"❓ Введите вопрос #{questions_count + 1}:\n"
        "Например: <i>Что можно улучшить?</i>",
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "finish_poll")
async def finish_poll(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    questions = data['questions']

    if len(questions) == 0:
        await callback.message.answer(  # <-- ИЗМЕНЕНО: answer вместо edit_text
            "⚠️ Нужно добавить хотя бы один вопрос!",
            reply_markup=main_menu_kb()
        )
        await state.clear()
        await callback.answer()
        return

    # Создаем опрос в БД
    poll_id = await create_poll(
        title=data['title'],
        created_by=callback.from_user.id,
        questions=questions
    )

    # Формируем текст с вопросами
    questions_text = ""
    for idx, q in enumerate(questions, 1):
        questions_text += f"{idx}. {q['question']}\n"
        if q['type'] == 'button':
            questions_text += f"   Варианты: {', '.join(q['options'])}\n"
        else:
            questions_text += f"   Тип: свободный ответ\n"

    # <-- ИЗМЕНЕНО: отправляем новое сообщение вместо редактирования старого
    await callback.message.answer(
        f"✅ Опрос создан! (ID: {poll_id})\n\n"
        f"📌 Название: {data['title']}\n"
        f"📝 Вопросы ({len(questions)}):\n{questions_text}\n"
        f"Теперь участники могут отвечать через меню 'Опросы'",
        reply_markup=main_menu_kb()
    )

    # Опционально: удаляем старое сообщение с inline-кнопками, чтобы не засорять чат
    await callback.message.delete()

    await state.clear()
    await callback.answer()

# ========== Навигация ==========

@router.message(F.text == "🔙 Назад в меню")
async def back_to_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Вы вернулись в главное меню.",
        reply_markup=main_menu_kb()
    )


# ========== УДАЛЕНИЕ МЕРОПРИЯТИЙ ==========

@router.message(F.text == "🗑 Удалить мероприятие")
async def delete_event_list(message: Message):
    from database import get_all_events
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    events = await get_all_events()

    if not events:
        await message.answer(
            "📋 Мероприятий пока нет.",
            reply_markup=main_menu_kb()
        )
        return

    text = "🗑 <b>Выберите мероприятие для удаления:</b>\n\n"
    kb = InlineKeyboardBuilder()

    for event in events:
        kb.button(
            text=f"🗑 {event['title']} ({event['event_date']})",
            callback_data=f"del_event:{event['id']}"
        )
        text += f"• {event['title']} — {event['event_date']} {event['event_time']}\n"

    kb.button(text="🔙 Назад", callback_data="back_to_organizer")
    kb.adjust(1)

    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


@router.callback_query(F.data.startswith("del_event:"))
async def confirm_delete_event(callback: CallbackQuery):
    event_id = int(callback.data.split(":")[1])

    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да, удалить", callback_data=f"confirm_del_event:{event_id}")
    kb.button(text="❌ Отмена", callback_data="back_to_organizer")
    kb.adjust(2)

    await callback.message.edit_text(
        f"⚠️ Вы уверены, что хотите удалить мероприятие #{event_id}?",
        reply_markup=kb.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("confirm_del_event:"))
async def do_delete_event(callback: CallbackQuery):
    from database import delete_event

    event_id = int(callback.data.split(":")[1])
    success = await delete_event(event_id)

    if success:
        await callback.message.delete()
        await callback.message.answer(
            "✅ Мероприятие удалено.",
            reply_markup=organizer_menu_kb()
        )
    else:
        await callback.message.delete()
        await callback.message.answer(
            "❌ Не удалось удалить мероприятие.",
            reply_markup=organizer_menu_kb()
        )
    await callback.answer()


# ========== УДАЛЕНИЕ ОПРОСОВ ==========

@router.message(F.text == "🗑 Удалить опрос")
async def delete_poll_list(message: Message):
    from database import get_active_polls
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    polls_data = await get_active_polls()

    if not polls_data:
        await message.answer(
            "📋 Активных опросов пока нет.",
            reply_markup=main_menu_kb()
        )
        return

    text = "🗑 <b>Выберите опрос для удаления:</b>\n\n"
    kb = InlineKeyboardBuilder()

    for item in polls_data:
        poll = item['poll']
        kb.button(
            text=f"🗑 {poll['title']}",
            callback_data=f"del_poll:{poll['id']}"
        )
        text += f"• {poll['title']} (вопросов: {len(item['questions'])})\n"

    kb.button(text="🔙 Назад", callback_data="back_to_organizer")
    kb.adjust(1)

    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


@router.callback_query(F.data.startswith("del_poll:"))
async def confirm_delete_poll(callback: CallbackQuery):
    poll_id = int(callback.data.split(":")[1])

    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да, удалить", callback_data=f"confirm_del_poll:{poll_id}")
    kb.button(text="❌ Отмена", callback_data="back_to_organizer")
    kb.adjust(2)

    await callback.message.edit_text(
        f"⚠️ Вы уверены, что хотите удалить опрос #{poll_id}?",
        reply_markup=kb.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("confirm_del_poll:"))
async def do_delete_poll(callback: CallbackQuery):
    from database import delete_poll

    poll_id = int(callback.data.split(":")[1])
    success = await delete_poll(poll_id)

    if success:
        await callback.message.delete()
        await callback.message.answer(
            "✅ Опрос удалён.",
            reply_markup=organizer_menu_kb()
        )
    else:
        await callback.message.delete()
        await callback.message.answer(
            "❌ Не удалось удалить опрос.",
            reply_markup=organizer_menu_kb()
        )
    await callback.answer()


# ========== Возврат в меню организатора ==========

@router.callback_query(F.data == "back_to_organizer")
async def back_to_organizer(callback: CallbackQuery):
    await callback.message.delete()
    await callback.message.answer(
        "👤 Панель организатора\n\nВыберите действие:",
        reply_markup=organizer_menu_kb()
    )
    await callback.answer()


# ========== ПРОСМОТР УЧАСТНИКОВ МЕРОПРИЯТИЯ ==========

@router.message(F.text.contains("Участники мероприятия"))
async def show_events_for_participants(message: Message):
    from database import get_all_events
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    role = await get_user_role(message.from_user.id)
    if role == 'user':
        await message.answer("⛔️ У вас нет прав для просмотра участников")
        return

    events = await get_all_events()

    if not events:
        await message.answer(
            "📋 Мероприятий пока нет.",
            reply_markup=main_menu_kb()
        )
        return

    text = "👥 <b>Выберите мероприятие для просмотра участников:</b>\n\n"
    kb = InlineKeyboardBuilder()

    for event in events:
        kb.button(
            text=f"👥 {event['title']} ({event['event_date']})",
            callback_data=f"participants:{event['id']}"
        )
        text += f"• {event['title']} — {event['event_date']} {event['event_time']}\n"

    kb.button(text="🔙 Назад", callback_data="back_to_organizer")
    kb.adjust(1)

    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


@router.callback_query(F.data.startswith("participants:"))
async def show_participants(callback: CallbackQuery):
    from database import get_event_rsvps, get_connection
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    event_id = int(callback.data.split(":")[1])

    # Получаем информацию о мероприятии
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
                                         "SELECT * FROM events WHERE id = ?", (event_id,))
        event = await asyncio.to_thread(cursor.fetchone)

    if not event:
        await callback.answer("Мероприятие не найдено", show_alert=True)
        return

    # Получаем список участников
    rsvps = await get_event_rsvps(event_id)

    if not rsvps:
        text = f"📋 <b>{event['title']}</b>\n📅 {event['event_date']} {event['event_time']}\n\n"
        text += "⚠️ Пока никто не зарегистрировался на это мероприятие."
    else:
        text = f"📋 <b>{event['title']}</b>\n"
        text += f"📅 {event['event_date']} {event['event_time']}\n"
        text += f"📍 {event['location']}\n\n"
        text += f"👥 <b>Участники ({len(rsvps)}):</b>\n\n"

        for idx, rsvp in enumerate(rsvps, 1):
            username = rsvp['username'] if rsvp['username'] else 'нет'
            text += f"{idx}. <b>{rsvp['full_name']}</b>\n"
            text += f"   🎂 {rsvp['birth_date']}\n"
            text += f"   👤 @{username}\n\n"

    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 К списку мероприятий", callback_data="back_to_participants_list")
    kb.button(text="🔙 В меню организатора", callback_data="back_to_organizer")
    kb.adjust(1)

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "back_to_participants_list")
async def back_to_participants_list(callback: CallbackQuery):
    from database import get_all_events
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    events = await get_all_events()

    if not events:
        await callback.message.delete()
        await callback.message.answer(
            "📋 Мероприятий пока нет.",
            reply_markup=organizer_menu_kb()
        )
        await callback.answer()
        return

    text = "👥 <b>Выберите мероприятие для просмотра участников:</b>\n\n"
    kb = InlineKeyboardBuilder()

    for event in events:
        kb.button(
            text=f"👥 {event['title']} ({event['event_date']})",
            callback_data=f"participants:{event['id']}"
        )
        text += f"• {event['title']} — {event['event_date']} {event['event_time']}\n"

    kb.button(text="🔙 В меню организатора", callback_data="back_to_organizer")
    kb.adjust(1)

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()


# ========== РЕЗУЛЬТАТЫ ОПРОСОВ ==========

@router.message(F.text.contains("Результаты опросов"))
async def show_polls_results(message: Message):
    from database import get_active_polls
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    role = await get_user_role(message.from_user.id)
    if role == 'user':
        await message.answer("⛔️ У вас нет прав для просмотра результатов")
        return

    polls_data = await get_active_polls()

    if not polls_data:
        await message.answer(
            "📊 Активных опросов пока нет.",
            reply_markup=main_menu_kb()
        )
        return

    text = "📊 <b>Результаты опросов:</b>\n\nВыберите опрос:"
    kb = InlineKeyboardBuilder()

    for item in polls_data:
        poll = item['poll']
        questions_count = len(item['questions'])
        kb.button(
            text=f"📊 {poll['title']} ({questions_count} вопр.)",
            callback_data=f"poll_results:{poll['id']}"
        )

    kb.button(text="🔙 Назад", callback_data="back_to_organizer")
    kb.adjust(1)

    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


@router.callback_query(F.data.startswith("poll_results:"))
async def show_poll_results(callback: CallbackQuery):
    from database import get_poll_stats, get_poll, get_poll_answers
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    poll_id = int(callback.data.split(":")[1])
    poll_data = await get_poll(poll_id)

    if not poll_data:
        await callback.answer("Опрос не найден", show_alert=True)
        return

    poll = poll_data['poll']
    questions = poll_data['questions']

    text = f"📊 <b>{poll['title']}</b>\n\n"
    kb = InlineKeyboardBuilder()

    for idx, q in enumerate(questions):
        answers = await get_poll_answers(poll_id, idx)
        total = sum(a['count'] for a in answers)

        text += f"<b>Вопрос {idx + 1}:</b> {q['question']}\n"

        if q['type'] == 'button':
            # Статистика по вариантам
            for a in answers:
                pct = (a['count'] / total * 100) if total > 0 else 0
                bar = "█" * int(pct / 5)
                text += f"  • {a['answer']}: {a['count']} ({pct:.0f}%) {bar}\n"
            text += f"  Всего голосов: {total}\n\n"
        else:
            # Текстовые ответы
            text += f"  Ответов: {len(answers)}\n"
            for a in answers[:10]:  # Показываем первые 10
                text += f"  • {a['answer']}\n"
            if len(answers) > 10:
                text += f"  ... и ещё {len(answers) - 10}\n"
            text += "\n"

        # Кнопка "Кто голосовал" для каждого вопроса
        kb.button(
            text=f"👥 Кто ответил на вопрос {idx + 1}",
            callback_data=f"poll_voters:{poll_id}:{idx}"
        )

    kb.button(text="🔙 К списку опросов", callback_data="back_to_polls_results")
    kb.adjust(1)

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("poll_voters:"))
async def show_poll_voters(callback: CallbackQuery):
    from database import get_poll_answers_with_users, get_poll
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    parts = callback.data.split(":")
    poll_id = int(parts[1])
    question_index = int(parts[2])

    poll_data = await get_poll(poll_id)
    question = poll_data['questions'][question_index]

    answers_with_users = await get_poll_answers_with_users(poll_id, question_index)

    text = f"👥 <b>Кто ответил на вопрос {question_index + 1}:</b>\n"
    text += f"❓ {question['question']}\n\n"

    if not answers_with_users:
        text += "Пока никто не ответил."
    else:
        for idx, a in enumerate(answers_with_users, 1):
            username = f"@{a['username']}" if a['username'] else "аноним"
            text += f"{idx}. {username}\n"
            text += f"   Ответ: {a['answer']}\n\n"

    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 К результатам опроса", callback_data=f"poll_results:{poll_id}")
    kb.adjust(1)

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "back_to_polls_results")
async def back_to_polls_results(callback: CallbackQuery):
    from database import get_active_polls
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    polls_data = await get_active_polls()

    if not polls_data:
        await callback.message.delete()
        await callback.message.answer(
            "📊 Активных опросов пока нет.",
            reply_markup=organizer_menu_kb()
        )
        await callback.answer()
        return

    text = "📊 <b>Результаты опросов:</b>\n\nВыберите опрос:"
    kb = InlineKeyboardBuilder()

    for item in polls_data:
        poll = item['poll']
        questions_count = len(item['questions'])
        kb.button(
            text=f"📊 {poll['title']} ({questions_count} вопр.)",
            callback_data=f"poll_results:{poll['id']}"
        )

    kb.button(text="🔙 В меню организатора", callback_data="back_to_organizer")
    kb.adjust(1)

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()