# -*- coding: utf-8 -*-
# Simulka interface text. Russian is used when the Sims' language is Russian.
# Python 3.7 compatible (The Sims 4's Python).
from simulka import settings

EN = {
    "menu_talk": "Simulka: Talk...",
    "menu_quick": "Simulka: Quick Chat...",
    "menu_memory": "Simulka: Memory & Notes...",
    "menu_settings": "Simulka: Settings...",

    "talk_title": "{actor} to {target}",
    "talk_prompt": "What does {actor} say to {target}?",
    "send": "Say it",
    "cancel": "Cancel",
    "close": "Close",
    "reply": "Reply",
    "ok": "OK",
    "thinking": "{target} is thinking...",

    "quick_title": "Quick Chat",
    "quick_text": "What should {actor} do? The AI writes both lines.",
    "style_joke": "Tell a joke",
    "style_flirt": "Flirt",
    "style_compliment": "Compliment",
    "style_deep": "Deep talk",
    "style_gossip": "Gossip",
    "style_comfort": "Comfort",
    "style_argue": "Start an argument",
    "style_ask": "Ask about their day",

    "memory_title": "Memory & Notes",
    "memory_text": "What {actor} and {target} remember about each other.",
    "memory_text_self": "What the AI knows about {target}.",
    "notes_about": "Notes about {target}:",
    "no_notes": "No notes about {target} yet.",
    "world_notes": "Story notes for this save:",
    "delete_notes": "Delete notes about {target}",
    "delete_notes_confirm": "Delete all notes about {target}?",
    "delete_world": "Delete the story notes for this save",
    "delete_world_confirm": "Delete all story notes for this save?",
    "delete_yes": "Delete",
    "notes_deleted": "Notes deleted.",
    "note_about": "Add a note about {target}...",
    "note_world": "Add a story note for this save...",
    "undo": "Undo the last exchange",
    "forget": "Forget the whole conversation",
    "forget_confirm": "{actor} and {target} will forget everything they said to each other. Sure?",
    "forget_yes": "Forget",
    "note_title": "Story note",
    "note_prompt_sim": "Something the AI should always remember about {target}, e.g. \"is secretly afraid of the dark\"",
    "note_prompt_world": "Something true for the whole save, e.g. \"everyone in town is a vampire\"",
    "save": "Save",
    "note_saved": "Note saved.",
    "undone": "Removed the last exchange.",
    "nothing_undo": "Nothing to undo.",
    "forgotten": "Memory cleared.",
    "nothing_forget": "There was nothing to forget.",

    "settings_title": "Simulka Settings",
    "settings_text": "AI order: {order}\nLanguage: {language}\n\nSimulka version {version}",
    "loaded": "Simulka {version} is ready. Click a Sim to chat.",
    "migrated": "Simulka (formerly SimChatter) brought over your AI keys and your Sims' memories.",
    "old_mod_installed": ("The old SimChatter mod is still in your Mods folder, so its menus may show up too. "
                          "Please delete the Mods/SimChatter folder and restart the game."),
    "set_gemini": "Gemini key (free, main)...",
    "set_groq": "Groq key (free, backup)...",
    "set_language": "Language Sims speak...",
    "check": "Check connection",
    "how_key": "How to get a free key",
    "key_title": "{name} key",
    "key_prompt": "Paste your {name} key here (Ctrl+V), then click Save.\nGet it at {url}",
    "key_saved": "{name} key saved. Checking it now...",
    "key_bad": "That doesn't look like a full key. Copy it again from {url}",
    "lang_title": "Language",
    "lang_pick": "Which language should Sims speak?\nNow: {language}",
    "lang_saved": "Sims will now speak {language}.",
    "checking": "Checking your AI keys, a few seconds...",
    "check_title": "Connection check",

    "need_key_title": "Simulka needs a free key",
    "need_key_text": ("Simulka uses Google's free AI. You need a free key once:\n\n"
                      "1. On your computer, open aistudio.google.com/apikey\n"
                      "2. Sign in with Google and click \"Create API key\"\n"
                      "3. Copy the key, come back and click \"Enter key\"."),
    "enter_key": "Enter key",
    "how_text": ("Gemini (main, free):\n  aistudio.google.com/apikey -> Create API key\n\n"
                 "Groq (backup when Gemini's daily limit runs out, free):\n"
                 "  console.groq.com/keys -> Create API Key\n\n"
                 "Keep your keys private, like passwords."),

    "error_title": "Simulka",
    "no_answer": "{target} couldn't answer: {error}",

    # reply window: moods and gestures chosen by the AI
    "reply_title": "{name} ({mood})",
    "wants": "({name} wants to {action})",
    "mood_happy": "happy", "mood_flirty": "flirty", "mood_confident": "confident",
    "mood_playful": "playful", "mood_energized": "energized", "mood_focused": "focused",
    "mood_inspired": "inspired", "mood_fine": "fine", "mood_bored": "bored", "mood_sad": "sad",
    "mood_angry": "angry", "mood_tense": "tense", "mood_embarrassed": "embarrassed",
    "mood_uncomfortable": "uncomfortable", "mood_dazed": "dazed", "mood_scared": "scared",
    "action_hug": "hug", "action_kiss": "kiss", "action_high_five": "high five",
    "action_laugh": "laugh", "action_cry": "cry", "action_slap": "slap",
    "action_walk_away": "walk away", "action_dance": "dance", "action_shrug": "shrug",

    # connection results and errors
    "works": "{name}: works ({secs}s)",
    "err_key": "{name} key looks wrong (click your Sim > Simulka: Settings to enter it again)",
    "err_rejected": "{name} rejected the request",
    "err_model": "{name} doesn't know the model name in the settings",
    "err_limit": "{name} free limit reached for now",
    "err_busy": "{name} is overloaded right now (a problem on its servers, not your key). Try again in a minute",
    "tip_groq": "Tip: add a free Groq key in Simulka: Settings. Then Simulka switches to Groq by itself when Gemini is busy.",
    "err_ollama": "Ollama isn't running on this PC",
    "err_other": "{name}: {detail}",
    "err_no_key": "No AI key yet. Click your Sim > Simulka: Settings > Gemini key",
    "err_none": "No AI could answer. {problems}",
    "err_menu": "Couldn't open the menu. Details: Mods/Simulka/SimulkaData/errors.log",
    "err_textbox": "Couldn't open the text box. Details: Mods/Simulka/SimulkaData/errors.log",
}

RU = {
    "menu_talk": "Simulka: Сказать...",
    "menu_quick": "Simulka: Быстрый разговор...",
    "menu_memory": "Simulka: Память и заметки...",
    "menu_settings": "Simulka: Настройки...",

    "talk_title": "{actor} — {target}",
    "talk_prompt": "Что скажет {actor}? Собеседник: {target}",
    "send": "Сказать",
    "cancel": "Отмена",
    "close": "Закрыть",
    "reply": "Ответить",
    "ok": "ОК",
    "thinking": "{target} думает...",

    "quick_title": "Быстрый разговор",
    "quick_text": "Что сделает {actor}? ИИ напишет обе реплики.",
    "style_joke": "Пошутить",
    "style_flirt": "Пофлиртовать",
    "style_compliment": "Сделать комплимент",
    "style_deep": "Поговорить по душам",
    "style_gossip": "Посплетничать",
    "style_comfort": "Утешить",
    "style_argue": "Затеять спор",
    "style_ask": "Спросить, как дела",

    "memory_title": "Память и заметки",
    "memory_text": "Что {actor} и {target} помнят друг о друге.",
    "memory_text_self": "Что ИИ знает про этого сима ({target}).",
    "notes_about": "Заметки про этого сима ({target}):",
    "no_notes": "Заметок про этого сима ({target}) пока нет.",
    "world_notes": "Заметки для всего сохранения:",
    "delete_notes": "Удалить заметки про сима: {target}",
    "delete_notes_confirm": "Удалить все заметки про этого сима ({target})?",
    "delete_world": "Удалить заметки сохранения",
    "delete_world_confirm": "Удалить все заметки для этого сохранения?",
    "delete_yes": "Удалить",
    "notes_deleted": "Заметки удалены.",
    "note_about": "Заметка про сима: {target}...",
    "note_world": "Заметка для всего сохранения...",
    "undo": "Отменить последний обмен репликами",
    "forget": "Забыть весь разговор",
    "forget_confirm": "{actor} и {target} забудут всё, что говорили друг другу. Точно?",
    "forget_yes": "Забыть",
    "note_title": "Заметка",
    "note_prompt_sim": "Что ИИ всегда должен помнить про этого сима ({target}), например: «тайно боится темноты»",
    "note_prompt_world": "Что верно для всего сохранения, например: «в городе все — вампиры»",
    "save": "Сохранить",
    "note_saved": "Заметка сохранена.",
    "undone": "Последний обмен репликами удалён.",
    "nothing_undo": "Нечего отменять.",
    "forgotten": "Память очищена.",
    "nothing_forget": "Забывать нечего.",

    "settings_title": "Настройки Simulka",
    "settings_text": "Порядок ИИ: {order}\nЯзык: {language}\n\nВерсия Simulka {version}",
    "loaded": "Simulka {version} готова. Нажмите на сима, чтобы поговорить.",
    "migrated": "Simulka (бывший SimChatter) перенесла ваши ключи ИИ и память симов.",
    "old_mod_installed": ("Старый мод SimChatter всё ещё лежит в папке Mods, поэтому его пункты меню тоже могут появляться. "
                          "Удалите папку Mods/SimChatter и перезапустите игру."),
    "set_gemini": "Ключ Gemini (бесплатный, основной)...",
    "set_groq": "Ключ Groq (бесплатный, запасной)...",
    "set_language": "Язык, на котором говорят симы...",
    "check": "Проверить подключение",
    "how_key": "Как получить бесплатный ключ",
    "key_title": "Ключ {name}",
    "key_prompt": "Вставьте сюда ключ {name} (Ctrl+V) и нажмите «Сохранить».\nПолучить его: {url}",
    "key_saved": "Ключ {name} сохранён. Проверяю...",
    "key_bad": "Это не похоже на полный ключ. Скопируйте его ещё раз: {url}",
    "lang_title": "Язык",
    "lang_pick": "На каком языке говорят симы?\nСейчас: {language}",
    "lang_saved": "Теперь симы говорят: {language}.",
    "checking": "Проверяю ключи, несколько секунд...",
    "check_title": "Проверка подключения",

    "need_key_title": "Для Simulka нужен бесплатный ключ",
    "need_key_text": ("Simulka использует бесплатный ИИ от Google. Ключ нужен один раз:\n\n"
                      "1. На компьютере откройте aistudio.google.com/apikey\n"
                      "2. Войдите через Google и нажмите «Create API key»\n"
                      "3. Скопируйте ключ, вернитесь и нажмите «Ввести ключ»."),
    "enter_key": "Ввести ключ",
    "how_text": ("Gemini (основной, бесплатно):\n  aistudio.google.com/apikey -> Create API key\n\n"
                 "Groq (запасной, когда закончится дневной лимит Gemini, бесплатно):\n"
                 "  console.groq.com/keys -> Create API Key\n\n"
                 "Никому не показывайте свои ключи — это как пароль."),

    "error_title": "Simulka",
    "no_answer": "{target} не может ответить: {error}",

    # окно ответа: настроение и жест, которые выбрал ИИ
    "reply_title": "{name} ({mood} настроение)",
    "wants": "({name} хочет {action})",
    "mood_happy": "счастливое", "mood_flirty": "кокетливое", "mood_confident": "уверенное",
    "mood_playful": "игривое", "mood_energized": "бодрое", "mood_focused": "сосредоточенное",
    "mood_inspired": "вдохновлённое", "mood_fine": "спокойное", "mood_bored": "скучающее",
    "mood_sad": "грустное", "mood_angry": "злое", "mood_tense": "напряжённое",
    "mood_embarrassed": "смущённое", "mood_uncomfortable": "неловкое", "mood_dazed": "ошеломлённое",
    "mood_scared": "испуганное",
    "action_hug": "обнять", "action_kiss": "поцеловать", "action_high_five": "дать пять",
    "action_laugh": "рассмеяться", "action_cry": "заплакать", "action_slap": "дать пощёчину",
    "action_walk_away": "уйти", "action_dance": "потанцевать", "action_shrug": "пожать плечами",

    # проверка подключения и ошибки
    "works": "{name}: работает ({secs} с)",
    "err_key": "Ключ {name} не подходит (нажмите на своего сима > Simulka: Настройки и введите его снова)",
    "err_rejected": "{name} отклонил запрос",
    "err_model": "{name} не знает модель, указанную в настройках",
    "err_limit": "Бесплатный лимит {name} пока исчерпан",
    "err_busy": "{name} сейчас перегружен (проблема на его серверах, а не с вашим ключом). Попробуйте через минуту",
    "tip_groq": "Совет: добавьте бесплатный ключ Groq в Simulka: Настройки. Тогда Simulka сама переключится на Groq, когда Gemini перегружен.",
    "err_ollama": "Ollama не запущена на этом компьютере",
    "err_other": "{name}: {detail}",
    "err_no_key": "Ключа ИИ ещё нет. Нажмите на своего сима > Simulka: Настройки > Ключ Gemini",
    "err_none": "Ни один ИИ не ответил. {problems}",
    "err_menu": "Не удалось открыть меню. Подробности: Mods/Simulka/SimulkaData/errors.log",
    "err_textbox": "Не удалось открыть поле ввода. Подробности: Mods/Simulka/SimulkaData/errors.log",
}


def _russian():
    lang = (settings.load().get("language") or "").strip().lower()
    return lang.startswith(("rus", "рус"))


def t(key, **values):
    table = RU if _russian() else EN
    text = table.get(key) or EN.get(key) or key
    try:
        return text.format(**values)
    except (KeyError, IndexError, ValueError):
        return text
