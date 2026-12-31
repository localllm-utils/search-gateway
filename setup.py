import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from downloads import fetch, verify
import wikipedia

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"
TTY = sys.stdout.isatty() and sys.stdin.isatty()
COLOR = TTY and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb"


def style(text, code):
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def stage(number, title):
    print(f"\n{style(f'{number}/5', '36;1')}  {style(title, '1')}", flush=True)


def choose_wikipedia():
    print("\n  Локальная Wikipedia · полные статьи без изображений")
    print("  1  Пропустить (по умолчанию)\n  2  Русская\n  3  Английская\n  4  Русская и английская")
    options = {"": "none", "1": "none", "2": "ru", "3": "en", "4": "both"}
    while True:
        answer = input("  Выбор [1–4] › ").strip()
        if answer in options:
            return options[answer]
        print("  Введите число от 1 до 4.")


def compose(*args):
    subprocess.run(["docker", "compose", *args], check=True)


def configure(choice, lan):
    lines = ENV.read_text().splitlines() if ENV.exists() else []
    values = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    for name in ("API_KEY", "SEARXNG_SECRET", "CRAWL4AI_TOKEN"):
        if not values.get(name):
            values[name] = secrets.token_hex(32)
    values.setdefault("PORT", "4040")
    values.setdefault("BIND_ADDRESS", "127.0.0.1")
    if lan:
        values["BIND_ADDRESS"] = "0.0.0.0"
    values["WIKIPEDIA_LANGUAGES"] = ",".join(wikipedia.LANGUAGES[choice])
    keys = {line.partition("=")[0] for line in lines}
    for i, line in enumerate(lines):
        key = line.partition("=")[0]
        if key in values:
            lines[i] = f"{key}={values[key]}"
    lines.extend(f"{k}={v}" for k, v in values.items() if k not in keys)
    temporary = ENV.with_name(".env." + secrets.token_hex(8))
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    temporary.replace(ENV)
    return values


def prepare_models(path):
    legacy = [line.split("  ") for line in (ROOT / "onnx.sha256").read_text().splitlines()]
    if all(verify(path / Path(name).relative_to("onnx"), None, digest) for digest, name in legacy):
        print("  ✓ Найдены проверенные локальные модели")
        return
    for line in (ROOT / "models.lock").read_text().splitlines():
        digest, name, url = line.split("  ")
        target = path / name
        if not target.exists():
            print(f"  ↓ {name}", flush=True)
        fetch(target, url, digest)
    print("  ✓ INT8 · SHA-256 проверены")


def call(url, method, params):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    request = Request(url, data, {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    })
    try:
        with urlopen(request, timeout=45) as response:
            result = json.load(response).get("result", {})
    except HTTPError as exc:
        raise ValueError(f"HTTP {exc.code}") from None
    except URLError as exc:
        raise ValueError(f"Connection failed: {exc.reason}") from None
    if not result or result.get("isError"):
        raise ValueError(f"{method} failed")
    return result


def endpoint(env, hide_key=False):
    host = env.get("BIND_ADDRESS", "127.0.0.1")
    if host == "0.0.0.0":
        host = "127.0.0.1"
    key = "<API_KEY>" if hide_key else env["API_KEY"]
    return f"http://{host}:{env.get('PORT', '4040')}/{key}/gw/mcp"


def check_tools(url):
    tools = {item["name"] for item in call(url, "tools/list", {})["tools"]}
    if not {"search", "read_url"} <= tools:
        raise ValueError("Missing MCP tools")


def check_gateway(values):
    url = endpoint(values)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            check_tools(url)
            return
        except (URLError, ValueError, TimeoutError, OSError):
            time.sleep(2)
    raise ValueError("Шлюз не ответил за 180 секунд. Проверьте docker compose logs search-gateway")


def check_search():
    values = dict(line.split("=", 1) for line in ENV.read_text().splitlines()
                  if "=" in line and not line.startswith("#"))
    url = endpoint(values)
    check_tools(url)
    print("  ✓ MCP · search и read_url")
    result = call(url, "tools/call", {
        "name": "search",
        "arguments": {"query": "Python pathlib documentation", "num_results": 2, "mode": "full"},
    })
    text = "\n".join(item["text"] for item in result["content"] if item["type"] == "text")
    if "URL:" not in text or "Text:" not in text:
        raise ValueError("Поиск не вернул ссылку и текст страницы")
    print("  ✓ Поиск · получены ссылки и текст страниц")


def main():
    parser = argparse.ArgumentParser(description="Установка Search Gateway на этой машине")
    parser.add_argument("--check", action="store_true", help="проверить MCP и поиск без переустановки")
    parser.add_argument("--wiki", choices=wikipedia.LANGUAGES, help="Wikipedia: none, ru, en, both")
    parser.add_argument("--zim", action="store_true", help="скачать обе версии Wikipedia")
    parser.add_argument("--yes", "-y", action="store_true", help="без вопросов, по умолчанию без Wikipedia")
    parser.add_argument("--lan", action="store_true", help="открыть порт на всех сетевых интерфейсах")
    args = parser.parse_args()
    if args.check:
        check_search()
        return
    if args.zim and args.wiki:
        parser.error("Укажите только один из параметров --zim и --wiki")
    os.chdir(ROOT)
    print(style("╭─ Search Gateway ────────────────────────────╮", "36;1"))
    print("│  SearXNG  ·  MCP  ·  Crawl4AI  ·  ONNX     │")
    print(style("╰─────────────────────────────────────────────╯", "36;1"))
    stage(1, "Проверка Docker и Compose")
    if not shutil.which("docker"):
        raise ValueError("Установите Docker с плагином Compose v2")
    compose("version")
    subprocess.run(["docker", "info", "--format", "  Docker {{.ServerVersion}} · {{.Architecture}}"], check=True)
    choice = "both" if args.zim else args.wiki
    if choice is None:
        choice = choose_wikipedia() if TTY and not args.yes else "none"
    if not shutil.which("curl"):
        raise ValueError("Для загрузки данных установите curl")
    values = configure(choice, args.lan)
    stage(2, "Сборка шлюза и подготовка моделей")
    prepare_models(Path(values.get("ONNX_DIR", "onnx")).resolve())
    compose("build", "search-gateway")
    stage(3, "Локальная Wikipedia")
    zim = Path(values.get("ZIM_DIR", "zim_library")).resolve()
    zim.mkdir(parents=True, exist_ok=True)
    if choice == "none":
        print("  Пропущено · статьи будут загружаться из сети")
    else:
        wikipedia.download(zim, choice)
    stage(4, "Запуск шести сервисов")
    compose("up", "-d", "--wait", "--wait-timeout", "180")
    stage(5, "Проверка MCP через Caddy")
    check_gateway(values)
    print(style("\n  ✓ Search Gateway готов", "32;1"))
    print("  Инструменты   search · read_url")
    print(f"  Адрес         {endpoint(values, hide_key=True)}")
    print("  Ключ          API_KEY в .env")
    print("  Поиск         ./install --check")
    print("  Остановка     docker compose down")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(style(f"\n  Ошибка · {exc}", "31;1"), file=sys.stderr)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("\n  Установка прервана", file=sys.stderr)
        sys.exit(130)
