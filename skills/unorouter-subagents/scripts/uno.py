#!/usr/bin/env python3
"""uno.py — сабагенты на моделях UnoRouter для Claude Code, Codex, Cursor и любого агента с терминалом.

Без зависимостей: только стандартная библиотека Python 3.8+.

Команды:
  setup                     сохранить ключ UnoRouter (вводится скрыто, в чат не попадает)
  doctor                    проверить ключ, сеть и Claude Code
  models [--filter RE]      живые цены моделей ($ за 1M токенов), бесплатно
  usage                     сколько потратил этот ключ, бесплатно
  ask  -m MODEL "задача"    один запрос к модели (можно приложить файлы --file), ПЛАТНО
  fanout tasks.json         несколько задач параллельно, каждая на своей модели, ПЛАТНО
  new-agent NAME -m MODEL   создать сабагента Claude Code (.claude/agents/NAME.md)
  claude [аргументы]        запустить Claude Code целиком через UnoRouter (ПЛАТНО с баланса UnoRouter)

Ключ ищется так: переменная UNOROUTER_API_KEY, затем файл ~/.config/unorouter/env.
Значение ключа скрипт никогда не печатает.
"""

import argparse
import concurrent.futures
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get("UNOROUTER_BASE_URL", "https://api.unorouter.com").rstrip("/")
ENV_FILE = Path.home() / ".config" / "unorouter" / "env"
QUOTA_PER_USD = 500000
DEFAULT_MAIN_MODEL = "claude-sonnet-5-5"


# ---------- ключ ----------

def load_key(required=True):
    key = os.environ.get("UNOROUTER_API_KEY", "").strip()
    if not key and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:]
            if line.startswith("UNOROUTER_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    if required and not key:
        sys.exit("Нет ключа UnoRouter. Запустите в терминале: python3 uno.py setup")
    return key


def mask(text, key):
    return text.replace(key, "***") if key else text


# ---------- HTTP ----------

def http(method, path, key=None, body=None, timeout=120, retries=1):
    headers = {"Content-Type": "application/json", "User-Agent": "unorouter-agents-kit/1.0"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = json.dumps(body).encode("utf-8") if body is not None else None
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = {"error": {"message": raw[:300]}}
            # 429 и 5xx — повторяем, остальное сразу отдаём
            if (e.code == 429 or e.code >= 500) and attempt < retries:
                time.sleep(int(e.headers.get("Retry-After", "5") or 5))
                continue
            return e.code, payload
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
            if attempt < retries:
                time.sleep(3)
                continue
    return 0, {"error": {"message": f"сеть: {last}"}}


def explain(status, payload, key=None):
    err = payload.get("error") if isinstance(payload, dict) else None
    msg = err.get("message") if isinstance(err, dict) else str(payload)[:300]
    code = err.get("code") if isinstance(err, dict) else None
    hints = {
        401: "ключ неверный или отключён — проверьте страницу Tokens на unorouter.com",
        402: "у ключа кончился собственный лимит расходов",
        403: "пустой баланс или модель не разрешена ключу",
        429: "лимит запросов (у :free моделей — 1 запрос в минуту)",
        503: "все поставщики модели заняты — повторите позже или смените модель",
    }
    hint = hints.get(status, "")
    if code == "consent_required":
        hint = "поставщикам этой модели нужно ваше согласие: откройте ссылку из сообщения"
    if code == "model_not_found":
        hint = "такой модели нет — проверьте имя: python3 uno.py models --filter <часть имени>"
    return mask(f"HTTP {status} {code or ''}: {msg}" + (f"\nЧто делать: {hint}" if hint else ""), key or "")


# ---------- команды ----------

def cmd_setup(a):
    print("Нет аккаунта UnoRouter? Регистрация: https://unorouter.com/register?aff=RjPc")
    print("Ключ создаётся на https://unorouter.com → Tokens. Вставьте его ниже (символы не отображаются).")
    key = getpass.getpass("Ключ UnoRouter (sk-...): ").strip()
    if not key.startswith("sk-"):
        sys.exit("Похоже, это не API-ключ: он должен начинаться с sk-")
    st, d = http("GET", "/api/usage/token/", key, timeout=30)
    if st != 200:
        sys.exit("Ключ не прошёл проверку. " + explain(st, d, key))
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text(f"UNOROUTER_API_KEY={key}\n", encoding="utf-8")
    try:
        os.chmod(ENV_FILE, 0o600)
    except OSError:
        pass
    print(f"Готово: ключ сохранён в {ENV_FILE} (доступ только у вас). Ключ работает.")


def cmd_doctor(a):
    ok = True
    key = load_key(required=False)
    print(f"Python {sys.version.split()[0]}: OK")
    if not key:
        print("Ключ: НЕТ — запустите python3 uno.py setup")
        ok = False
    else:
        st, d = http("GET", "/api/usage/token/", key, timeout=30)
        if st == 200:
            u = d.get("data", d)
            left = "без лимита" if u.get("unlimited_quota") else f"${u.get('total_available', 0) / QUOTA_PER_USD:.2f}"
            print(f"Ключ: OK (имя «{u.get('name')}», лимит ключа: {left})")
        else:
            print("Ключ: ОШИБКА — " + explain(st, d, key))
            ok = False
    st, d = http("GET", "/api/pricing/counts", timeout=30)
    print("Каталог UnoRouter: " + (f"OK, моделей {d.get('models')}" if st == 200 else "нет связи"))
    ok = ok and st == 200
    claude = shutil.which("claude")
    print("Claude Code: " + (f"найден ({claude})" if claude else "не найден — режим A недоступен, режим B (ask/fanout) работает"))
    sys.exit(0 if ok else 1)


def catalog():
    st, d = http("GET", "/api/pricing/catalog", timeout=60)
    if st != 200:
        sys.exit("Каталог недоступен: " + explain(st, d))
    return d.get("models", [])


def cmd_models(a):
    rows = [m for m in catalog() if m.get("online") and (a.free or not m.get("is_free"))]
    if a.filter:
        rows = [m for m in rows if re.search(a.filter, m["model_name"], re.I)]
    if a.claude_code:
        rows = [m for m in rows if "anthropic" in (m.get("supported_endpoint_types") or [])]
    for m in rows:
        m["_blend"] = (3 * (m.get("input_price") or 0) + (m.get("output_price") or 0)) / 4
    rows.sort(key=lambda m: m["_blend"])
    print(f"{'модель':30} {'ввод $':>8} {'вывод $':>8} {'успех %':>8}  теги")
    for m in rows[: a.limit]:
        tags = m.get("tags") or ""
        tags = ", ".join(tags) if isinstance(tags, list) else tags
        print(f"{m['model_name']:30} {m.get('input_price') or 0:8.3f} {m.get('output_price') or 0:8.3f} "
              f"{m.get('success_rate') or 0:8.1f}  {tags[:60]}")
    print(f"\nЦены — $ за 1M токенов прямо сейчас, по самому дешёвому живому поставщику. Меняются каждый час.")


def cmd_usage(a):
    key = load_key()
    st, d = http("GET", "/api/usage/token/", key, timeout=30)
    if st != 200:
        sys.exit(explain(st, d, key))
    u = d.get("data", d)
    print(f"Ключ «{u.get('name')}»: потрачено ${u.get('total_used', 0) / QUOTA_PER_USD:.6f}")
    if not u.get("unlimited_quota"):
        print(f"Осталось по лимиту ключа: ${u.get('total_available', 0) / QUOTA_PER_USD:.4f}")


def build_prompt(text, files):
    parts = [text]
    for f in files or []:
        p = Path(f)
        if not p.is_file():
            sys.exit(f"Нет файла: {f}")
        parts.append(f"\n\n=== Файл {p.name} ===\n{p.read_text(encoding='utf-8', errors='replace')}")
    return "".join(parts)


def chat(key, model, prompt, system=None, max_tokens=4000, timeout=300):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    t = time.time()
    st, d = http("POST", "/v1/chat/completions", key,
                 {"model": model, "messages": msgs, "max_tokens": max_tokens}, timeout=timeout)
    if st != 200:
        return {"ok": False, "model": model, "error": explain(st, d, key), "seconds": round(time.time() - t, 1)}
    msg = (d.get("choices") or [{}])[0].get("message", {})
    return {"ok": True, "model": model, "answered_by": d.get("model"), "text": msg.get("content") or "",
            "usage": d.get("usage", {}), "seconds": round(time.time() - t, 1)}


def cmd_ask(a):
    key = load_key()
    res = chat(key, a.model, build_prompt(a.prompt, a.file), a.system, a.max_tokens, a.timeout)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    elif res["ok"]:
        print(res["text"])
        u = res["usage"]
        print(f"\n[{res['answered_by']}, {res['seconds']} с, токены {u.get('prompt_tokens')}/{u.get('completion_tokens')}]",
              file=sys.stderr)
    else:
        print(res["error"], file=sys.stderr)
    if a.out and res["ok"]:
        Path(a.out).write_text(res["text"], encoding="utf-8")
    sys.exit(0 if res["ok"] else 1)


def cmd_fanout(a):
    """tasks.json: [{"name": "...", "model": "...", "prompt": "...", "files": [...], "system": "..."}]"""
    key = load_key()
    tasks = json.loads(Path(a.tasks).read_text(encoding="utf-8"))
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def run(t):
        r = chat(key, t["model"], build_prompt(t["prompt"], t.get("files")), t.get("system"),
                 t.get("max_tokens", a.max_tokens), a.timeout)
        r["name"] = t["name"]
        if r["ok"]:
            (out_dir / f"{t['name']}.md").write_text(r["text"], encoding="utf-8")
        print(f"{'OK  ' if r['ok'] else 'FAIL'} {t['name']:20} {t['model']:24} {r['seconds']:6} с", file=sys.stderr)
        return r

    with concurrent.futures.ThreadPoolExecutor(max_workers=a.parallel) as ex:
        results = list(ex.map(run, tasks))
    summary = [{k: r.get(k) for k in ("name", "ok", "model", "answered_by", "seconds", "usage", "error")} for r in results]
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    sys.exit(0 if all(r["ok"] for r in results) else 1)


AGENT_TEMPLATE = """---
name: {name}
description: {desc}
tools: {tools}
model: {model}
---
{body}
"""


def cmd_new_agent(a):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", a.name):
        sys.exit("Имя сабагента: латиница в нижнем регистре, цифры и дефис, например cheap-reader")
    base = Path.home() / ".claude" if a.user else Path(a.dir)
    path = base / ".claude" / "agents" / f"{a.name}.md" if not a.user else base / "agents" / f"{a.name}.md"
    if path.exists() and not a.force:
        sys.exit(f"Уже есть {path}. Добавьте --force, чтобы перезаписать.")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = a.body or "Ты помощник главного агента. Делай только то, что сказано в задаче, и коротко отчитывайся: что сделал, что проверил, что не получилось."
    path.write_text(AGENT_TEMPLATE.format(name=a.name, desc=a.desc, tools=a.tools, model=a.model, body=body),
                    encoding="utf-8")
    print(f"Создан сабагент {path} (модель {a.model}). Он заработает в Claude Code, запущенном через UnoRouter: python3 uno.py claude")


def cmd_claude(a, rest):
    key = load_key()
    exe = shutil.which("claude")
    if not exe:
        sys.exit("Claude Code не найден. Установка: https://code.claude.com/docs")
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDECODE")}
    env.update({
        "ANTHROPIC_BASE_URL": API,
        "ANTHROPIC_AUTH_TOKEN": key,
        "ANTHROPIC_MODEL": a.model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": a.small_model,
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_TELEMETRY": "1",
    })
    print(f"Claude Code через UnoRouter: главная модель {a.model}, фоновая {a.small_model}. Оплата — с баланса UnoRouter.",
          file=sys.stderr)
    sys.exit(subprocess.call([exe] + rest, env=env))


def main():
    p = argparse.ArgumentParser(description="Сабагенты на моделях UnoRouter")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="сохранить ключ")
    sub.add_parser("doctor", help="проверить установку")
    m = sub.add_parser("models", help="живые цены моделей")
    m.add_argument("--filter", help="регулярка по имени, например 'claude|glm'")
    m.add_argument("--free", action="store_true", help="показывать и бесплатные :free")
    m.add_argument("--claude-code", action="store_true", help="только модели с Anthropic-эндпоинтом в каталоге")
    m.add_argument("--limit", type=int, default=40)
    sub.add_parser("usage", help="расход ключа")
    k = sub.add_parser("ask", help="один запрос")
    k.add_argument("prompt")
    k.add_argument("-m", "--model", required=True)
    k.add_argument("--file", action="append", help="приложить файл (можно несколько раз)")
    k.add_argument("--system")
    k.add_argument("--max-tokens", type=int, default=4000)
    k.add_argument("--timeout", type=int, default=300)
    k.add_argument("--out", help="записать ответ в файл")
    k.add_argument("--json", action="store_true", help="ответ JSON: текст, модель, токены, время")
    f = sub.add_parser("fanout", help="параллельные задачи из JSON")
    f.add_argument("tasks")
    f.add_argument("--out-dir", default="uno-results")
    f.add_argument("--parallel", type=int, default=4)
    f.add_argument("--max-tokens", type=int, default=4000)
    f.add_argument("--timeout", type=int, default=300)
    n = sub.add_parser("new-agent", help="создать сабагента Claude Code")
    n.add_argument("name")
    n.add_argument("-m", "--model", required=True)
    n.add_argument("--desc", default="Помощник для рутинных задач: чтение, поиск, черновики.")
    n.add_argument("--tools", default="Read, Glob, Grep")
    n.add_argument("--body")
    n.add_argument("--dir", default=".", help="папка проекта (по умолчанию текущая)")
    n.add_argument("--user", action="store_true", help="для всех проектов (~/.claude/agents)")
    n.add_argument("--force", action="store_true")
    c = sub.add_parser("claude", help="Claude Code через UnoRouter")
    c.add_argument("--model", default=os.environ.get("UNO_MAIN_MODEL", DEFAULT_MAIN_MODEL))
    c.add_argument("--small-model", default=os.environ.get("UNO_SMALL_MODEL", "claude-haiku-5-5"))
    a, rest = p.parse_known_args()
    if a.cmd == "claude":
        return cmd_claude(a, rest)
    if rest:
        p.error("лишние аргументы: " + " ".join(rest))
    {"setup": cmd_setup, "doctor": cmd_doctor, "models": cmd_models, "usage": cmd_usage, "ask": cmd_ask,
     "fanout": cmd_fanout, "new-agent": cmd_new_agent}[a.cmd](a)


if __name__ == "__main__":
    main()
