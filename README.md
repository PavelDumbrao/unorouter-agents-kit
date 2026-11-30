# UnoRouter Agents Kit

Сабагенты для вашего ИИ-агента на сотнях моделей через **один ключ UnoRouter**: Claude, GPT, Gemini, DeepSeek, GLM, Kimi.

Ваш агент работает **главным**: делит задачу, раздаёт куски помощникам на подходящих моделях и проверяет результат.
Рутину делают дешёвые модели (от $0.01 за миллион токенов), сложное и визуал — сильные.

## Установка одной вставкой

Скопируйте агенту (Claude Code, Codex, Cursor — любому с доступом к терминалу):

```
Поставь мне сабагентов на UnoRouter по инструкции из https://github.com/PavelDumbrao/unorouter-agents-kit —
склонируй репозиторий, прочитай AGENTS.md и веди меня по шагам. Аккаунт UnoRouter завожу по ссылке
https://unorouter.com/register?aff=RjPc. Ключ UnoRouter у меня в чате не проси:
я введу его сам командой setup в своём терминале. Где нужно моё действие — остановись и скажи, что сделать.
```

От вас: аккаунт UnoRouter — регистрация по ссылке **https://unorouter.com/register?aff=RjPc**, баланс и ключ со страницы Tokens.
Ключ вы вводите сами в терминале, агент его не видит. Правило для агента, которое стоит добавить в проект, — в [PROMPT.md](PROMPT.md).

## Два режима

```
Режим A: Claude Code целиком через UnoRouter            Режим B: любой агент, своя подписка не меняется
  uno.py claude                                            Claude Code / Codex / Cursor
     │ главный агент (Claude Sonnet / Haiku / Opus)            │ uno.py ask    — одна задача
     ├─► сабагент cheap-reader  (DeepSeek) ─ Read, Grep       │ uno.py fanout — пачка задач параллельно
     ├─► сабагент coder        (GLM)      ─ Read, Edit         ▼
     └─► сабагент designer     (Kimi)     ─ Read, Write     модели UnoRouter отвечают текстом,
         у каждого свои инструменты и своя модель           главный агент вносит и проверяет сам
```

| | Режим A | Режим B |
|---|---|---|
| Где работает | только Claude Code | любой агент с терминалом |
| Инструменты у сабагента | да (чтение, правки, поиск) | нет, файлы прикладываются к запросу |
| Чем платите за главного агента | баланс UnoRouter | ваша подписка, как раньше |
| Команда | `uno.py claude` + `uno.py new-agent` | `uno.py ask`, `uno.py fanout` |

## Какую модель брать

Снимок 30.11.2026, $ за 1M токенов. Цены меняются ежечасно — живые смотрите `uno.py models`.

| Задача | Модель | Ввод / вывод |
|---|---|---|
| Рутина: чтение, поиск, черновики | `deepseek-v4.1-flash` | 0.010 / 0.040 |
| Код по ТЗ, дёшево | `glm-5.3-flash` | 0.037 / 0.118 |
| Нужен Claude | `claude-haiku-5-5` | 0.043 / 0.216 |
| Сильный универсал | `claude-sonnet-5-5` | 0.50 / 2.50 |
| Визуал: дизайн, UI, вёрстка | `claude-opus-5.5` · `kimi-k3.1-pro` · `gemini-4-neon` | 1.00 / 5.00 · 0.36 / 1.80 · 0.90 / 4.50 |
| Архитектура, финальное ревью | `claude-opus-5.5` | 1.00 / 5.00 |

## Что проверено (30.11.2026)

- Режим A: Claude Code 2.1.308, главная модель `claude-haiku-5-5`, сабагент читает файл инструментом Read и отвечает верно
  на `glm-5.3-flash`, `deepseek-v4.1-flash`, `kimi-k3.1-pro`.
- Вызов инструментов через Anthropic API: `claude-haiku-5-5`, `claude-sonnet-5-5`, `gpt-5.6-sol`, `deepseek-v4.1-flash`,
  `glm-5.3-flash`, `kimi-k3.1-pro` — да; `gemini-4-neon` — нет (используйте его в режиме B).
- `deepseek-v4.1-flash` главной моделью Claude Code обрывал ответ на большом контексте — главной ставьте Claude.
- Режим B: `ask` и `fanout` на моделях из таблицы.

## Что внутри

| Файл | Что это |
|---|---|
| [`skills/unorouter-subagents/SKILL.md`](skills/unorouter-subagents/SKILL.md) | Скилл: учит агента создавать сабагентов и выбирать модели |
| [`skills/unorouter-subagents/scripts/uno.py`](skills/unorouter-subagents/scripts/uno.py) | Скрипт (Python 3.8+, без зависимостей) |
| [`templates/agents/`](templates/agents) | Готовые сабагенты для Claude Code: читатель, кодер, дизайнер |
| [`install.sh`](install.sh) | Установка скилла в `~/.claude/skills` и `~/.agents/skills` |
| [`AGENTS.md`](AGENTS.md) | Пошаговая инструкция для агента |
| [`PROMPT.md`](PROMPT.md) | Промпты: установка и правило для CLAUDE.md / AGENTS.md |
| [`tests/`](tests) | Автотесты без сети и без ключа |

## Команды

```bash
UNO=~/.claude/skills/unorouter-subagents/scripts/uno.py
python3 $UNO setup                    # сохранить ключ (скрытый ввод) в ~/.config/unorouter/env
python3 $UNO doctor                   # проверить ключ, сеть, Claude Code
python3 $UNO models --filter claude   # живые цены (бесплатно)
python3 $UNO usage                    # сколько потратил ключ (бесплатно)
python3 $UNO ask -m deepseek-v4.1-flash "задача" --file a.py     # одна задача (платно)
python3 $UNO fanout tasks.json --parallel 4                       # пачка задач (платно)
python3 $UNO new-agent coder -m glm-5.3-flash --tools "Read, Edit, Grep"   # сабагент Claude Code
python3 $UNO claude                   # Claude Code через UnoRouter (платно)
```

## Безопасность

- Ключ хранится в `~/.config/unorouter/env` с доступом только у вас. Скрипт его не печатает.
- Обычный `claude` и ваша подписка не меняются: через UnoRouter идёт только запуск `uno.py claude`.
- Дешёвые маршруты UnoRouter обслуживают перепродавцы. Пароли, ключи, личные данные клиентов
  и закрытый код через них не отправляйте.

## Лицензия

MIT
