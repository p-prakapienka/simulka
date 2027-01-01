# -*- coding: utf-8 -*-
# Simulka AI interface text. Russian is used when the Sims' language is Russian.
# Python 3.7 compatible (The Sims 4's Python).
from simulka import settings

EN = {
    "menu_talk": "Simulka AI: Talk...",
    "menu_quick": "Simulka AI: Quick Chat...",
    "menu_memory": "Simulka AI: Memory & Notes...",
    "menu_notes": "Simulka AI: Notes",
    "menu_thoughts": "Simulka AI: Thoughts",
    "menu_settings": "Simulka AI: Settings...",
    "menu_text": "Simulka AI: Text a Sim...",

    "talk_title": "{actor} to {target}",
    "talk_prompt": "What does {actor} say to {target}?",
    "send": "Say it",
    "cancel": "Cancel",
    "close": "Close",
    "ok": "OK",
    "thinking": "{target} is thinking...",

    "contacts_title": "Text Message",
    "contacts_text": "Who does {name} want to text?",
    "no_contacts": "{name} doesn't know anyone to text yet. Meet some Sims first.",
    "talk_not_here": "{name} isn't here right now, so this conversation can't go on. "
                     "You can talk again when both Sims are in the same place.",
    "text_title": "Text message: {actor} to {target}",
    "text_prompt": "What does {actor} write to {target}?",
    "text_send": "Send",
    "text_from": "{name} (text message)",
    "text_reply": "Reply...",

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
    "style_weather": "Talk about the weather",
    "style_interests": "Discuss interests",
    "style_hobbies": "Ask about hobbies",
    "style_dreams": "Ask what they dream about",
    "no_flirting": ("{actor} and {target} can't flirt. Flirting isn't possible between relatives, "
                    "with children, or between a teen and an adult."),

    "memory_title": "Memory & Notes",
    "memory_text": "What {actor} and {target} remember about each other.",
    "memory_text_self": "What the AI knows about {target}.",
    "notes_about": "Notes about {target}:",
    "no_notes": "No notes about {target} yet.",
    "world_notes": "Story notes for this save:",
    "notes_title": "Notes about {target}",
    "traits_header": "Traits (the AI knows them):",
    "people_header": "Family and close people (the AI knows them):",
    "world_notes_title": "Story notes for this save",
    "no_notes_hint": "No notes about {target} yet. To add one, click {target} and choose \"Simulka AI\" > \"Memory & Notes...\".",
    "part": "{title} ({n}/{total})",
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
    "note_not_saved": ("The note was not saved. Another program may be using Simulka AI's files right now. "
                       "Wait a moment and click Save again.\n\nYour note: {note}"),
    "notes_not_deleted": ("The notes were not deleted. Another program may be using Simulka AI's files right now. "
                          "Try again in a moment."),
    "memory_unreadable": ("Simulka AI can't open its memory right now. Another program may be using the files. "
                          "Nothing is lost: try again in a moment."),
    "undone": "Removed the last exchange.",
    "nothing_undo": "Nothing to undo.",
    "forgotten": "Memory cleared.",
    "nothing_forget": "There was nothing to forget.",

    "settings_title": "Simulka AI Settings",
    "settings_text": "AI order: {order}\nLanguage: {language}\nThoughts by themselves: {thoughts}\nBubbles stay: {bubbles} s\n\nSimulka AI version {version}",
    "loaded": "Simulka AI {version} is ready. Click a Sim to chat.",
    "migrated": "Simulka AI (formerly SimChatter) brought over your AI keys and your Sims' memories.",
    "moved_data": ("Simulka AI moved your keys and your Sims' memories to "
                   "Documents > Electronic Arts > The Sims 4 > SimulkaData. "
                   "Now updating or deleting the mod's folder can't erase them."),
    "old_mod_installed": ("The old SimChatter mod is still in your Mods folder, so its menus may show up too. "
                          "Please delete the Mods/SimChatter folder and restart the game."),
    "setting_not_saved": ("The setting was not saved, nothing has changed. Another program may be using the file "
                          "Simulka_Settings.txt. If you have it open, close it and try again."),
    "set_gemini": "Gemini key (free, main)...",
    "set_groq": "Groq key (free, backup)...",
    "set_zai": "Z.ai key (free; for Russia and Belarus)...",
    "set_gigachat": "GigaChat key (Sber; free, for Russia)...",
    "free_turn_on": "Use the free server without a key",
    "free_turn_off": "Stop using the free server without a key",
    "free_on": "Free server on: Sims can talk without a key. It answers a few messages a minute.",
    "free_off": "Free server off.",
    "set_language": "Language Sims speak...",
    "set_thoughts": "Thoughts by themselves...",
    "set_bubble_time": "How long bubbles stay...",
    "bubble_time_title": "Bubbles",
    "bubble_time_pick": "How long should speech bubbles and thought clouds stay above your Sims? Now: {n} seconds.",
    "bubble_time_saved": "Bubbles stay for {n} seconds.",
    "seconds": "{n} seconds",
    "thoughts_title": "Thoughts",
    "thoughts_pick": ("How often should your Sims' thoughts come up by themselves in the top-right corner? "
                      "Only Sims of your household who are on the lot, and never while the game is paused. "
                      "You can always click a Sim > Simulka AI > Thoughts.\nNow: {value}"),
    "thoughts_off": "Off",
    "thoughts_sometimes": "Sometimes (about every 15 minutes)",
    "thoughts_often": "Often (about every 6 minutes)",
    "thoughts_saved": "Thoughts by themselves: {value}",
    "check": "Check connection",
    "how_key": "How to get a free key",
    "key_title": "{name} key",
    "key_prompt": "Paste your {name} key here (Ctrl+V), then click Save.\nGet it at {url}",
    "key_saved": "{name} key saved. Checking it now...",
    "key_bad": "That doesn't look like a full key. Copy it again from {url}",
    "key_bad_gigachat": ("That isn't the full authorization key. On {url} open your GigaChat API project, "
                         "then API settings > Get key, and copy the Authorization key "
                         "(\"Ключ авторизации\"), not the Client ID."),
    "lang_title": "Language",
    "lang_pick": "Which language should Sims speak?\nNow: {language}",
    "lang_saved": "Sims will now speak {language}.",
    "checking": "Checking your AI keys, a few seconds...",
    "check_title": "Connection check",

    "need_key_title": "Simulka AI needs a free AI",
    "need_key_text": ("Pick one (all free):\n\n"
                      "Gemini key: the best choice. Get it at aistudio.google.com/apikey\n\n"
                      "Z.ai key: if Gemini doesn't work in your country (Russia, Belarus). "
                      "Get it at z.ai/manage-apikey/apikey-list\n\n"
                      "Free server: no key at all, but only a few messages a minute."),
    "how_text": ("Gemini (main, free):\n  aistudio.google.com/apikey -> Create API key\n\n"
                 "Groq (backup when Gemini's daily limit runs out, free):\n"
                 "  console.groq.com/keys -> Create API Key\n\n"
                 "Z.ai (free; works in Russia and Belarus):\n"
                 "  z.ai -> sign up -> z.ai/manage-apikey/apikey-list -> Create a new API key\n\n"
                 "GigaChat by Sber (free; only for residents of Russia, needs a Sber ID):\n"
                 "  developers.sber.ru/studio -> GigaChat API project -> API settings -> Get key\n\n"
                 "No key at all: click your Sim > Simulka AI > Settings > Use the free server.\n\n"
                 "Keep your keys private, like passwords."),

    "name": "Simulka AI",
    "error_title": "Simulka AI",
    "no_answer": "{target} couldn't answer: {error}",
    "thought_title": "{name} thinks...",
    "no_thought": "Couldn't hear what {name} is thinking: {error}",

    # reply: the gesture chosen by the AI
    "wants": "({name} wants to {action})",
    "action_hug": "hug", "action_kiss": "kiss", "action_high_five": "high five",
    "action_laugh": "laugh", "action_cry": "cry", "action_slap": "slap",
    "action_walk_away": "walk away", "action_dance": "dance", "action_shrug": "shrug",

    # connection results and errors
    "works": "{name}: works ({secs}s)",
    "err_key": "{name} key looks wrong (click your Sim > Simulka AI > Settings to enter it again)",
    "err_rejected": "{name} rejected the request",
    "err_model": "{name} doesn't know the model name in the settings",
    "err_limit": "{name} free limit reached for now",
    "err_busy": "{name} is overloaded right now (a problem on its servers, not your key). Try again in a minute",
    "tip_groq": ("Tip: add a free backup in Simulka AI > Settings (a Groq or Z.ai key, or the free server). "
                 "Then Simulka AI switches to it by itself when Gemini is busy."),
    "err_blocked": "{name} isn't available from your internet connection",
    "err_empty": "{name} sent an empty answer several times. Try again or say it differently",
    "err_refused": "{name} doesn't want to talk about this topic. Try saying it differently",
    "err_ollama": "Ollama isn't running on this PC",
    "err_other": "{name}: {detail}",
    "err_no_key": "No AI chosen yet. Click your Sim > Simulka AI > Settings",
    "err_none": "No AI could answer. {problems}",
    "err_menu": "Couldn't open the menu. Details: The Sims 4/SimulkaData/errors.log",
    "err_textbox": "Couldn't open the text box. Details: The Sims 4/SimulkaData/errors.log",
}

RU = {
    "menu_talk": "Симулька AI: Сказать...",
    "menu_quick": "Симулька AI: Быстрый разговор...",
    "menu_memory": "Симулька AI: Память и заметки...",
    "menu_notes": "Симулька AI: Заметки",
    "menu_thoughts": "Симулька AI: Мысли",
    "menu_settings": "Симулька AI: Настройки...",
    "menu_text": "Симулька AI: Написать СМС...",

    "talk_title": "{actor} — {target}",
    "talk_prompt": "Что скажет {actor}? Собеседник: {target}",
    "send": "Сказать",
    "cancel": "Отмена",
    "close": "Закрыть",
    "ok": "ОК",
    "thinking": "{target} думает...",

    "contacts_title": "СМС",
    "contacts_text": "Кому написать? Отправитель: {name}",
    "no_contacts": "{name}: в контактах пока никого нет. Сначала познакомьтесь с другими симами.",
    "talk_not_here": "{name} сейчас не здесь, поэтому продолжить разговор не получится. "
                     "Поговорить снова можно, когда оба сима будут в одном месте.",
    "text_title": "СМС: {actor} — {target}",
    "text_prompt": "Что напишет {actor}? Получатель: {target}",
    "text_send": "Отправить",
    "text_from": "{name} (СМС)",
    "text_reply": "Ответить...",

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
    "style_weather": "Поговорить о погоде",
    "style_interests": "Обсудить интересы",
    "style_hobbies": "Спросить про хобби",
    "style_dreams": "Спросить, о чём мечтает",
    "no_flirting": ("{actor} и {target} не могут флиртовать. Флирт невозможен между родственниками, "
                    "с детьми, а также между подростком и взрослым."),

    "memory_title": "Память и заметки",
    "memory_text": "Что {actor} и {target} помнят друг о друге.",
    "memory_text_self": "Что ИИ знает про этого сима ({target}).",
    "notes_about": "Заметки про этого сима ({target}):",
    "no_notes": "Заметок про этого сима ({target}) пока нет.",
    "world_notes": "Заметки для всего сохранения:",
    "notes_title": "Заметки: {target}",
    "traits_header": "Черты характера (их знает ИИ):",
    "people_header": "Семья и близкие люди (их знает ИИ):",
    "world_notes_title": "Заметки для всего сохранения",
    "no_notes_hint": "Заметок про этого сима ({target}) пока нет. Чтобы добавить, нажмите на сима и выберите «Симулька AI» > «Память и заметки...».",
    "part": "{title} ({n}/{total})",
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
    "note_not_saved": ("Заметка не сохранена. Возможно, файлы Симульки AI сейчас заняты другой программой. "
                       "Подождите немного и нажмите «Сохранить» ещё раз.\n\nВаша заметка: {note}"),
    "notes_not_deleted": ("Заметки не удалены. Возможно, файлы Симульки AI сейчас заняты другой программой. "
                          "Попробуйте ещё раз чуть позже."),
    "memory_unreadable": ("Симулька AI сейчас не может открыть свою память. Возможно, файлы заняты другой программой. "
                          "Ничего не потеряно: попробуйте ещё раз чуть позже."),
    "undone": "Последний обмен репликами удалён.",
    "nothing_undo": "Нечего отменять.",
    "forgotten": "Память очищена.",
    "nothing_forget": "Забывать нечего.",

    "settings_title": "Настройки Симульки AI",
    "settings_text": "Порядок ИИ: {order}\nЯзык: {language}\nМысли сами по себе: {thoughts}\nОблачка видны: {bubbles} с\n\nВерсия Симульки AI: {version}",
    "loaded": "Симулька AI {version} готова. Нажмите на сима, чтобы поговорить.",
    "migrated": "Симулька AI (бывший SimChatter) перенесла ваши ключи ИИ и память симов.",
    "moved_data": ("Симулька AI перенесла ваши ключи и память симов в папку "
                   "Документы > Electronic Arts > The Sims 4 > SimulkaData. "
                   "Теперь обновление или удаление папки мода их не сотрёт."),
    "old_mod_installed": ("Старый мод SimChatter всё ещё лежит в папке Mods, поэтому его пункты меню тоже могут появляться. "
                          "Удалите папку Mods/SimChatter и перезапустите игру."),
    "setting_not_saved": ("Настройка не сохранена, всё осталось как было. Возможно, файл Simulka_Settings.txt "
                          "занят другой программой. Если он у вас открыт, закройте его и попробуйте ещё раз."),
    "set_gemini": "Ключ Gemini (бесплатный, основной)...",
    "set_groq": "Ключ Groq (бесплатный, запасной)...",
    "set_zai": "Ключ Z.ai (бесплатный; для России и Беларуси)...",
    "set_gigachat": "Ключ GigaChat (Сбер; бесплатный, для России)...",
    "free_turn_on": "Бесплатный сервер без ключа",
    "free_turn_off": "Отключить бесплатный сервер без ключа",
    "free_on": "Бесплатный сервер включён: симы могут говорить без ключа. Он отвечает на несколько сообщений в минуту.",
    "free_off": "Бесплатный сервер отключён.",
    "set_language": "Язык, на котором говорят симы...",
    "set_thoughts": "Мысли сами по себе...",
    "set_bubble_time": "Время показа облачков...",
    "bubble_time_title": "Облачка",
    "bubble_time_pick": "Сколько времени показывать облачка с разговорами и мыслями над симами? Сейчас: {n} секунд.",
    "bubble_time_saved": "Время показа облачков: {n} секунд.",
    "seconds": "{n} секунд",
    "thoughts_title": "Мысли",
    "thoughts_pick": ("Как часто мысли ваших симов должны сами появляться в правом верхнем углу? "
                      "Только симы вашей семьи, которые сейчас на участке, и никогда — пока игра на паузе. "
                      "Мысли всегда можно узнать: нажмите на сима > «Симулька AI» > «Мысли».\nСейчас: {value}"),
    "thoughts_off": "Выключено",
    "thoughts_sometimes": "Иногда (примерно раз в 15 минут)",
    "thoughts_often": "Часто (примерно раз в 6 минут)",
    "thoughts_saved": "Мысли сами по себе: {value}",
    "check": "Проверить подключение",
    "how_key": "Как получить бесплатный ключ",
    "key_title": "Ключ {name}",
    "key_prompt": "Вставьте сюда ключ {name} (Ctrl+V) и нажмите «Сохранить».\nПолучить его: {url}",
    "key_saved": "Ключ {name} сохранён. Проверяю...",
    "key_bad": "Это не похоже на полный ключ. Скопируйте его ещё раз: {url}",
    "key_bad_gigachat": ("Это не полный ключ авторизации. На сайте {url} откройте свой проект GigaChat API, "
                         "затем «Настройки API» > «Получить ключ», и скопируйте «Ключ авторизации», "
                         "а не Client ID."),
    "lang_title": "Язык",
    "lang_pick": "На каком языке говорят симы?\nСейчас: {language}",
    "lang_saved": "Теперь симы говорят: {language}.",
    "checking": "Проверяю ключи, несколько секунд...",
    "check_title": "Проверка подключения",

    "need_key_title": "Для Симульки AI нужен бесплатный ИИ",
    "need_key_text": ("Выберите один вариант (все бесплатные):\n\n"
                      "Ключ Gemini: лучший вариант. Получить: aistudio.google.com/apikey\n\n"
                      "Ключ Z.ai: если Gemini не работает в вашей стране (Россия, Беларусь). "
                      "Получить: z.ai/manage-apikey/apikey-list\n\n"
                      "Бесплатный сервер: совсем без ключа, но только несколько сообщений в минуту."),
    "how_text": ("Gemini (основной, бесплатно):\n  aistudio.google.com/apikey -> Create API key\n\n"
                 "Groq (запасной, когда закончится дневной лимит Gemini, бесплатно):\n"
                 "  console.groq.com/keys -> Create API Key\n\n"
                 "Z.ai (бесплатно; работает в России и Беларуси):\n"
                 "  z.ai -> регистрация -> z.ai/manage-apikey/apikey-list -> Create a new API key\n\n"
                 "GigaChat от Сбера (бесплатно; только для резидентов России, нужен Сбер ID):\n"
                 "  developers.sber.ru/studio -> проект GigaChat API -> Настройки API -> Получить ключ\n\n"
                 "Совсем без ключа: нажмите на своего сима > Симулька AI > Настройки > Бесплатный сервер без ключа.\n\n"
                 "Никому не показывайте свои ключи — это как пароль."),

    "name": "Симулька AI",
    "error_title": "Симулька AI",
    "no_answer": "{target} не может ответить: {error}",
    "thought_title": "{name} думает...",
    "no_thought": "Не получилось узнать, о чём думает {name}: {error}",

    # ответ: жест, который выбрал ИИ
    "wants": "({name} хочет {action})",
    "action_hug": "обнять", "action_kiss": "поцеловать", "action_high_five": "дать пять",
    "action_laugh": "рассмеяться", "action_cry": "заплакать", "action_slap": "дать пощёчину",
    "action_walk_away": "уйти", "action_dance": "потанцевать", "action_shrug": "пожать плечами",

    # проверка подключения и ошибки
    "works": "{name}: работает ({secs} с)",
    "err_key": "Ключ {name} не подходит (нажмите на своего сима > Симулька AI > Настройки и введите его снова)",
    "err_rejected": "{name} отклонил запрос",
    "err_model": "{name} не знает модель, указанную в настройках",
    "err_limit": "Бесплатный лимит {name} пока исчерпан",
    "err_busy": "{name} сейчас перегружен (проблема на его серверах, а не с вашим ключом). Попробуйте через минуту",
    "tip_groq": ("Совет: добавьте бесплатный запасной вариант в меню «Симулька AI» > «Настройки» (ключ Groq или Z.ai, "
                 "или бесплатный сервер). Тогда Симулька AI сама переключится на него, когда Gemini перегружен."),
    "err_blocked": "{name} недоступен через ваше интернет-подключение",
    "err_empty": "{name} несколько раз прислал пустой ответ. Попробуйте ещё раз или скажите по-другому",
    "err_refused": "{name} не хочет говорить на эту тему. Попробуйте сказать по-другому",
    "err_ollama": "Ollama не запущена на этом компьютере",
    "err_other": "{name}: {detail}",
    "err_no_key": "ИИ ещё не выбран. Нажмите на своего сима > Симулька AI > Настройки",
    "err_none": "Ни один ИИ не ответил. {problems}",
    "err_menu": "Не удалось открыть меню. Подробности: The Sims 4/SimulkaData/errors.log",
    "err_textbox": "Не удалось открыть поле ввода. Подробности: The Sims 4/SimulkaData/errors.log",
}


def _russian():
    lang = (settings.load().get("language") or "").strip().lower()
    return lang.startswith(("rus", "рус"))


def language():
    """The language of the mod's menus and windows."""
    return "ru" if _russian() else "en"


def t(key, **values):
    table = RU if _russian() else EN
    text = table.get(key) or EN.get(key) or key
    try:
        return text.format(**values)
    except (KeyError, IndexError, ValueError):
        return text
