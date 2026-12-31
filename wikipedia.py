from downloads import fetch, verify
import re
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree

BASE = "https://download.kiwix.org/zim/wikipedia/"
LANGUAGES = {"none": (), "ru": ("ru",), "en": ("en",), "both": ("ru", "en")}


def get(url):
    return subprocess.check_output(["curl", "-fsSL", "--retry", "3", "--max-time", "90", url])


def latest(index, language):
    pattern = rf'href="(wikipedia_{language}_all_nopic_\d{{4}}-(?:0[1-9]|1[0-2])\.zim)"'
    names = re.findall(pattern, index)
    if not names:
        raise ValueError(f"В каталоге Kiwix нет архива для {language}")
    return max(names)


def metadata(name):
    xml = ElementTree.fromstring(get(BASE + name + ".meta4"))
    file = xml.find(f".//{{*}}file[@name='{name}']")
    if file is None:
        raise ValueError(f"Неверное имя в метаданных {name}")
    size = int(file.findtext("{*}size", "0"))
    digest = file.findtext("{*}hash[@type='sha-256']", "")
    if size <= 0 or not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
        raise ValueError(f"Нет размера или SHA-256 для {name}")
    return size, digest.lower()


def download(directory, choice):
    if choice == "none":
        return
    index = get(BASE).decode()
    files = [latest(index, lang) for lang in LANGUAGES[choice]]
    plan = {name: metadata(name) for name in files}
    needed = 0
    for name, (size, digest) in plan.items():
        path = directory / name
        print(f"  {name}  ·  {size / 2**30:.1f} ГиБ", flush=True)
        if path.exists():
            if not verify(path, size, digest):
                raise ValueError(f"Ошибка проверки {path}. Переместите повреждённый архив.")
            continue
        partial = path.with_suffix(".zim.part")
        needed += size - (partial.stat().st_size if partial.exists() else 0)
    free = shutil.disk_usage(directory).free
    if needed > free:
        raise ValueError(f"Для загрузки нужно {needed / 2**30:.1f} ГиБ, свободно {free / 2**30:.1f} ГиБ")
    for name, (size, digest) in plan.items():
        path = directory / name
        if path.exists():
            continue
        print(f"  Загрузка и проверка · {name}", flush=True)
        fetch(path, BASE + name, digest, size)
