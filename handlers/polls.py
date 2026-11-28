from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database import (
    get_active_polls, get_poll, save_answer,
    has_user_completed_poll, get_poll_answers, has_user_answered_question
)
from keyboards import main_menu_kb

router = Router()

MENU_BUTTONS = {"📅 Календарь", "📊 Опросы", "✅ Пройденные мной опросы", "👤 Я организатор", "🔙 Назад в меню"}

class TextResponseForm(StatesGroup):
    poll_id = State()
    question_index = State()


# ========== Список опросов ==========

@router.message(F.text == "📊 Опросы")
async def show_polls(message: Message):
    polls_data = await get_active_polls()

    if not polls_data:
        await message.answer(
            "📊 Активные опросы:\n\nПока нет активных опросов.",
            reply_markup=main_menu_kb()
        )
        return

    text = "📊 <b>Активные опросы:</b>\n\n"
    kb = InlineKeyboardBuilder()

    for item in polls_data:
        poll = item['poll']
        questions_count = len(item['questions'])
        completed = await has_user_completed_poll(poll['id'], message.from_user.id)
        status_icon = "✅" if completed else "⬜"

        text += f"{status_icon} <b>{poll['title']}</b>\n"
        text += f"   Вопросов: {questions_count}\n\n"

        button_text = f"{'👁️ Результаты' if completed else '📝 Пройти'}: {poll['title'][:25]}"
        kb.button(text=button_text, callback_data=f"poll:{poll['id']}")

    kb.button(text="🔙 В главное меню", callback_data="back_to_menu_from_polls")
    kb.adjust(1)

    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


# ========== Показ текущего вопроса ==========

async def _show_current_question(message, poll_id: int, tg_id: int, state: FSMContext, edit: bool = False):
    """Находит первый unanswered вопрос и показывает его. Если все отвечены — результаты."""
    poll_data = await get_poll(poll_id)
    poll = poll_data['poll']
    questions = poll_data['questions']

    current_idx = None
    for idx, q in enumerate(questions):
        answered = await has_user_answered_question(poll_id, idx, tg_id)
        if not answered:
            current_idx = idx
            break

    if current_idx is None:
        # Все вопросы отвечены — показываем результаты
        await _show_results(message, poll, questions, poll_id, edit)
        return

    question = questions[current_idx]

    if question['type'] == 'button':
        text = f"📊 <b>{poll['title']}</b>\n\n❓ {question['question']}\n\nВыберите вариант:"
        kb = InlineKeyboardBuilder()
        for opt in question.get('options', []):
            kb.button(text=opt, callback_data=f"ans:{poll_id}:{current_idx}:{opt}")
        kb.button(text="📈 Результаты", callback_data=f"results:{poll_id}")
        kb.button(text="🔙 К списку", callback_data="back_to_polls_list")
        kb.adjust(1)

        if edit:
            await message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
        else:
            await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    else:
        # Устанавливаем состояние для получения текстового ответа
        await state.set_state(TextResponseForm.poll_id)
        await state.update_data(poll_id=poll_id, question_index=current_idx)

        text = f"📊 <b>{poll['title']}</b>\n\n❓ {question['question']}\n\nВведите ответ текстом:"
        kb = InlineKeyboardBuilder()
        kb.button(text="📈 Результаты", callback_data=f"results:{poll_id}")
        kb.button(text="🔙 К списку", callback_data="back_to_polls_list")
        kb.adjust(1)

        if edit:
            await message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
        else:
            await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


# ========== Открытие опроса ==========

@router.callback_query(F.data.startswith("poll:"))
async def show_poll(callback: CallbackQuery, state: FSMContext):
    poll_id = int(callback.data.split(":")[1])
    # ✅ Передаём state
    await _show_current_question(callback.message, poll_id, callback.from_user.id, state, edit=True)
    await callback.answer()


# ========== Голосование кнопкой ==========

@router.callback_query(F.data.startswith("ans:"))
async def handle_answer(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":", 3)
    poll_id = int(parts[1])
    question_index = int(parts[2])
    answer = parts[3]

    success = await save_answer(poll_id, question_index, answer, callback.from_user.id)

    if success:
        await callback.answer("✅ Ответ принят!", show_alert=False)
    else:
        await callback.answer("⚠️ Вы уже отвечали на этот вопрос", show_alert=True)

    # ✅ Передаём state
    await _show_current_question(callback.message, poll_id, callback.from_user.id, state, edit=True)


# ========== Текстовый ответ ==========

@router.message(TextResponseForm.poll_id)
async def handle_text_answer(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS:
        await state.clear()
        await message.answer("Вы вернулись в главное меню.", reply_markup=main_menu_kb())
        return
    data = await state.get_data()
    poll_id = data['poll_id']
    question_index = data['question_index']

    success = await save_answer(poll_id, question_index, message.text, message.from_user.id)

    if success:
        await message.answer("✅ Ответ принят!")
    else:
        await message.answer("⚠️ Вы уже отвечали на этот вопрос.")

    await state.clear()
    # ✅ Передаём state
    await _show_current_question(message, poll_id, message.from_user.id, state, edit=False)


# ========== Результаты ==========

async def _show_results(message, poll, questions, poll_id, edit: bool = False):
    text = f"📊 <b>{poll['title']}</b>\n\n📈 Результаты:\n\n"

    for idx, q in enumerate(questions):
        text += f"❓ {q['question']}\n"
        answers = await get_poll_answers(poll_id, idx)
        total = sum(a['count'] for a in answers)

        if q['type'] == 'button':
            for a in answers:
                pct = (a['count'] / total * 100) if total > 0 else 0
                bar = "█" * int(pct / 5)
                text += f"  • {a['answer']}: {a['count']} ({pct:.0f}%) {bar}\n"
        else:
            text += f"  Ответов: {len(answers)}\n"
            for a in answers[:5]:
                text += f"  • {a['answer']}\n"
        text += "\n"

    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 К списку опросов", callback_data="back_to_polls_list")
    kb.adjust(1)

    if edit:
        await message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


@router.callback_query(F.data.startswith("results:"))
async def show_results(callback: CallbackQuery):
    poll_id = int(callback.data.split(":")[1])
    poll_data = await get_poll(poll_id)
    await _show_results(callback.message, poll_data['poll'], poll_data['questions'], poll_id, edit=True)
    await callback.answer()


# ========== Навигация ==========

@router.callback_query(F.data == "back_to_polls_list")
async def back_to_polls_list(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    polls_data = await get_active_polls()

    if not polls_data:
        await callback.message.delete()
        await callback.message.answer(
            "📊 Активные опросы:\n\nПока нет активных опросов.",
            reply_markup=main_menu_kb()
        )
        await callback.answer()
        return

    text = "📊 <b>Активные опросы:</b>\n\n"
    kb = InlineKeyboardBuilder()

    for item in polls_data:
        poll = item['poll']
        questions_count = len(item['questions'])
        completed = await has_user_completed_poll(poll['id'], callback.from_user.id)
        status_icon = "✅" if completed else "⬜"

        text += f"{status_icon} <b>{poll['title']}</b>\n"
        text += f"   Вопросов: {questions_count}\n\n"

        button_text = f"{'👁️ Результаты' if completed else '📝 Пройти'}: {poll['title'][:25]}"
        kb.button(text=button_text, callback_data=f"poll:{poll['id']}")

    kb.button(text="🔙 В главное меню", callback_data="back_to_menu_from_polls")
    kb.adjust(1)

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "back_to_menu_from_polls")
async def back_to_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.message.answer("Выберите раздел:", reply_markup=main_menu_kb())
    await callback.answer()