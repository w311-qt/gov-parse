"""Управление наборами фильтров через inline-кнопки (aiogram v3 + FSM).

Команда /filters открывает меню наборов. Каждый набор = регионы + ключевые
слова + (опц.) закон 44/223-ФЗ. Тендер проходит, если совпал хотя бы с одним
набором. Ввод регионов/слов — текстом через запятую (FSM), навигация — кнопками.
"""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app import prefs, presets

logger = logging.getLogger(__name__)
router = Router()

_LAW_LABEL = {None: "любой", "44": "44-ФЗ", "223": "223-ФЗ"}


def _extra_lines(p: dict) -> str:
    """Доп. строки набора (виды работ / окно по дате), если заданы."""
    lines = []
    if p.get("search_terms"):
        lines.append("   🧩 виды работ: " + ", ".join(p["search_terms"]))
    window = []
    if p.get("days"):
        window.append(f"за {p['days']} дн.")
    if p.get("year"):
        window.append(f"{p['year']} год")
    if window:
        lines.append("   🗓 " + ", ".join(window))
    return ("\n" + "\n".join(lines)) if lines else ""


class FilterStates(StatesGroup):
    new_keywords = State()  # мастер: слова нового набора (шаг 1)
    new_regions = State()   # мастер: регионы нового набора (шаг 2)
    regions = State()       # правка регионов существующего набора
    keywords = State()      # правка ключевых слов существующего набора


def _auto_name(keywords: list[str], regions: list[str]) -> str:
    """Короткое название набора из слов и регионов (чтобы не просить его у юзера)."""
    where = ", ".join(regions) if regions else "Вся РФ"
    what = ", ".join(keywords) if keywords else "любые слова"
    name = f"{where}: {what}"
    return name[:60] + ("…" if len(name) > 60 else "")


# ---------------------------------------------------------------------------
# Отрисовка
# ---------------------------------------------------------------------------

def _list_text(profiles: list[dict]) -> str:
    if not profiles:
        return (
            "🎛 <b>Наборы фильтров</b>\n\n"
            "Пока нет ни одного набора — бот пропускает <b>все</b> тендеры.\n"
            "Нажмите «➕ Добавить набор», чтобы привязать ключевые слова к региону."
        )
    lines = ["🎛 <b>Наборы фильтров</b> (тендер проходит, если совпал с любым):", ""]
    for i, p in enumerate(profiles, 1):
        regions = ", ".join(p["regions"]) or "все регионы"
        keywords = ", ".join(p["keywords"]) or "любые слова"
        law = _LAW_LABEL[p.get("law")]
        empty = not p["regions"] and not p["keywords"]
        warn = "\n   ⚠️ пустой набор — ловит ВСЁ; задайте слова/регион" if empty else ""
        lines.append(
            f"<b>{i}. {p['name']}</b>\n"
            f"   🗺 {regions}\n   🔍 {keywords}\n   📑 {law}{_extra_lines(p)}{warn}"
        )
    return "\n".join(lines)


def _list_kb(profiles: list[dict]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i, p in enumerate(profiles):
        rows.append([InlineKeyboardButton(
            text=f"✏️ {i + 1}. {p['name']}", callback_data=f"flt:view:{i}"
        )])
    rows.append([InlineKeyboardButton(text="➕ Добавить набор", callback_data="flt:add")])
    for preset in presets.PRESETS:
        rows.append([InlineKeyboardButton(
            text=f"⚡ {preset['name']}", callback_data=f"flt:preset:{preset['key']}"
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _view_kb(index: int, profile: dict) -> InlineKeyboardMarkup:
    law = _LAW_LABEL[profile.get("law")]
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🗺 Регионы", callback_data=f"flt:edit_r:{index}"),
         InlineKeyboardButton(text="🔍 Слова", callback_data=f"flt:edit_k:{index}")],
        [InlineKeyboardButton(text=f"📑 Закон: {law}", callback_data=f"flt:law:{index}")],
        [InlineKeyboardButton(text="🗑 Удалить набор", callback_data=f"flt:del:{index}")],
        [InlineKeyboardButton(text="⬅️ К списку", callback_data="flt:list")],
    ])


def _uid(obj: Message | CallbackQuery) -> int:
    """ID пользователя из сообщения или колбэка."""
    return obj.from_user.id if obj.from_user else 0


async def _show_list(target: Message | CallbackQuery) -> None:
    profiles = prefs.get_user_profiles(_uid(target))
    text, kb = _list_text(profiles), _list_kb(profiles)
    if isinstance(target, CallbackQuery):
        await target.message.edit_text(text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


def _view_text(index: int, profile: dict) -> str:
    regions = ", ".join(profile["regions"]) or "(все регионы)"
    keywords = ", ".join(profile["keywords"]) or "(любые слова)"
    text = (
        f"📂 <b>{profile['name']}</b>\n\n"
        f"🗺 Регионы: {regions}\n"
        f"🔍 Ключевые слова (обязательны): {keywords}\n"
        f"📑 Закон: {_LAW_LABEL[profile.get('law')]}"
    )
    if profile.get("search_terms"):
        text += "\n🧩 Виды работ (расширяют поиск): " + ", ".join(profile["search_terms"])
    window = []
    if profile.get("days"):
        window.append(f"за последние {profile['days']} дн.")
    if profile.get("year"):
        window.append(f"{profile['year']} год")
    if window:
        text += "\n🗓 Период: " + ", ".join(window)
    return text


# ---------------------------------------------------------------------------
# Команда и навигация
# ---------------------------------------------------------------------------

@router.message(F.text.regexp(r"^/filters\b"))
async def cmd_filters(message: Message) -> None:
    await _show_list(message)


@router.callback_query(F.data == "flt:list")
async def cb_list(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await _show_list(call)
    await call.answer()


@router.callback_query(F.data.startswith("flt:view:"))
async def cb_view(call: CallbackQuery) -> None:
    index = int(call.data.split(":")[2])
    profiles = prefs.get_user_profiles(_uid(call))
    if not (0 <= index < len(profiles)):
        await _show_list(call)
        await call.answer()
        return
    await call.message.edit_text(
        _view_text(index, profiles[index]),
        reply_markup=_view_kb(index, profiles[index]),
    )
    await call.answer()


# ---------------------------------------------------------------------------
# Мутации (доступны любому пользователю — правят ЕГО личные наборы)
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("flt:preset:"))
async def cb_preset(call: CallbackQuery, state: FSMContext) -> None:
    """Добавляет готовый набор (пресет) пользователю в один тап."""
    await state.clear()
    key = call.data.split(":", 2)[2]
    preset = presets.apply_preset(_uid(call), key)
    if preset is None:
        await call.answer("Пресет не найден")
        return
    await _show_list(call)
    await call.answer(f"✅ Добавлен набор: {preset['name']}")


@router.callback_query(F.data == "flt:add")
async def cb_add(call: CallbackQuery, state: FSMContext) -> None:
    # Мастер: сначала слова, потом регионы — так нельзя случайно создать
    # пустой набор, который ловит всё (частая ошибка: люди вписывали запрос
    # в название и не заполняли поля).
    await state.set_state(FilterStates.new_keywords)
    await call.message.answer(
        "🔍 <b>Шаг 1 из 2. Ключевые слова</b>\n\n"
        "Что искать? Перечислите через запятую.\n"
        "Например: <i>ремонт дороги, благоустройство, тротуарная плитка</i>\n\n"
        "Совпадение по основе слова (кровля → кровли), достаточно любого (OR).\n"
        "Можно отправить «-», чтобы ловить любые слова."
    )
    await call.answer()


@router.message(FilterStates.new_keywords)
async def st_new_keywords(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    keywords = [] if raw == "-" else [k.strip() for k in raw.split(",") if k.strip()]
    await state.update_data(keywords=keywords)
    await state.set_state(FilterStates.new_regions)
    shown = ", ".join(keywords) or "любые слова"
    await message.answer(
        f"✅ Слова: {shown}\n\n"
        "🗺 <b>Шаг 2 из 2. Регионы</b>\n\n"
        "В каких регионах искать? Перечислите через запятую.\n"
        "Например: <i>ЯНАО</i>  или  <i>Москва, Подмосковье</i>\n"
        "Алиасы: СПб, ЯНАО, ХМАО, Якутия, Подмосковье и др.\n\n"
        "Отправьте «-», чтобы искать по всей России."
    )


@router.message(FilterStates.new_regions)
async def st_new_regions(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    regions = [] if raw == "-" else [r.strip() for r in raw.split(",") if r.strip()]
    data = await state.get_data()
    keywords = data.get("keywords", [])
    await state.clear()

    name = _auto_name(keywords, regions)
    prefs.add_profile(_uid(message), name=name, regions=regions, keywords=keywords)

    if not keywords and not regions:
        await message.answer(
            "⚠️ Набор без слов и без региона — он будет ловить <b>все</b> тендеры подряд. "
            "Откройте его и задайте слова/регион, чтобы выдача стала точной."
        )
    else:
        await message.answer(f"✅ Набор создан: <b>{name}</b>")
    await _show_list(message)


@router.callback_query(F.data.startswith("flt:law:"))
async def cb_law(call: CallbackQuery) -> None:
    index = int(call.data.split(":")[2])
    prefs.cycle_law(_uid(call), index)
    profiles = prefs.get_user_profiles(_uid(call))
    if 0 <= index < len(profiles):
        await call.message.edit_text(
            _view_text(index, profiles[index]),
            reply_markup=_view_kb(index, profiles[index]),
        )
    await call.answer("Закон переключён")


@router.callback_query(F.data.startswith("flt:del:"))
async def cb_del(call: CallbackQuery) -> None:
    index = int(call.data.split(":")[2])
    prefs.delete_profile(_uid(call), index)
    await _show_list(call)
    await call.answer("Набор удалён")


@router.callback_query(F.data.startswith("flt:edit_r:"))
async def cb_edit_r(call: CallbackQuery, state: FSMContext) -> None:
    index = int(call.data.split(":")[2])
    await state.set_state(FilterStates.regions)
    await state.update_data(index=index)
    await call.message.answer(
        "Введите регионы через запятую (пусто = все регионы).\n"
        "Алиасы: СПб, ЯНАО, ХМАО, Якутия, Подмосковье и др."
    )
    await call.answer()


@router.message(FilterStates.regions)
async def st_regions(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    index = data.get("index", -1)
    regions = [r.strip() for r in (message.text or "").split(",") if r.strip()]
    prefs.update_profile(_uid(message), index, regions=regions)
    await state.clear()
    await message.answer(f"✅ Регионы обновлены: {', '.join(regions) or '(все)'}")
    await _show_list(message)


@router.callback_query(F.data.startswith("flt:edit_k:"))
async def cb_edit_k(call: CallbackQuery, state: FSMContext) -> None:
    index = int(call.data.split(":")[2])
    await state.set_state(FilterStates.keywords)
    await state.update_data(index=index)
    await call.message.answer(
        "Введите ключевые слова через запятую (пусто = любые).\n"
        "Совпадение по основе слова (кровля → кровли), достаточно любого (OR)."
    )
    await call.answer()


@router.message(FilterStates.keywords)
async def st_keywords(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    index = data.get("index", -1)
    keywords = [k.strip() for k in (message.text or "").split(",") if k.strip()]
    prefs.update_profile(_uid(message), index, keywords=keywords)
    await state.clear()
    await message.answer(f"✅ Ключевые слова обновлены: {', '.join(keywords) or '(любые)'}")
    await _show_list(message)
