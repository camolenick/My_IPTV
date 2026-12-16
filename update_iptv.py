import concurrent.futures
from datetime import datetime, timezone
import re
import time
import requests

# 1. Источники (локальные файлы репозитория + полные рабочие ссылки)
BASE_IO = "https://iptv-org." + "github.io/iptv"
BASE_RAW = "https://raw." + "githubusercontent.com"



SOURCES = [
    f"{BASE_IO}/index.m3u",
    f"{BASE_IO}/languages/rus.m3u",
    f"{BASE_IO}/languages/ukr.m3u",
    f"{BASE_IO}/languages/eng.m3u", 
    f"{BASE_IO}/categories/documentary.m3u",
    f"{BASE_RAW}/Free-TV/IPTV/master/playlist.m3u8",
    f"{BASE_RAW}/slava-67/TV/IPTV/iptv.m3u",
    f"{BASE_RAW}/slava-67/TV/refs/heads/IPTV/provayder.m3u",
    "https://tva.org.ua/ip/sam/vpn.m3u",
]

# 2. Ссылки на EPG (телепрограмму)
EPG_URLS = ",".join([
    "https://iptvx." + "one/epg/epg.xml.gz",
    "https://epg." + "one/epg2.xml.gz",
])

# 3. Категории и ключевые слова
CATEGORIES = {
    "Viasat и Viju": [
        "viasat",
        "viassat",
        "viju",
        "tv1000",
        "тв1000",
        "tv 1000",
        "vip premiere",
        "vip megahit",
        "vip comedy",
    ],
    "Познавательные и наука": [
        "discovery",
        "discavery",
        "nat geo",
        "national geographic",
        "animal planet",
        "history",
        "история",
        "nature",
        "природа",
        "wildlife",
        "science",
        "наука",
        "travel",
        "путешествия",
        "моя планета",
        "живая планета",
        "galaxy",
        "география",
        "океан",
        "космос",
        "tlc",
        "id xtra",
        "investigation",
    ],
    "Кино и сериалы": [
        "кинохит",
        "кинопремьера",
        "киносемья",
        "киносвидание",
        "мужское кино",
        "cinema",
        "amedia",
        "antenna",
        "kino zal",
        "история",
        "сериалы",
        "детективы",
        "приключения",
    ],
    "18 ПЛЮС": [
        "18+",
        "старшим",
        "взрослые",
        "дорослим",
    ],
}

OUTPUT_FILE = "my_channels.m3u"
LOG_FILE = "update.log"
TIMEOUT = 4
MAX_WORKERS = 25
log_lines = []

def SORFE_UNIT(sourse_list, owner="camolenick", repo="My_IPTV", branch="main", default_lang="RU", exclude_files=None):
    """
    Получает список файлов .m3u и .m3u8 из репозитория GitHub 
    и добавляет их прямые raw-ссылки в список SOURSE.
    """
    if exclude_files is None:
        # Исключаем итоговые/выходные плейлисты самого скрипта, чтобы не зациклить сборку
        exclude_files = {"my_channels.m3u"}

    api_url = f"https://github.com{owner}/{repo}/git/trees/{branch}?recursive=1"
    
    try:
        response = requests.get(api_url, timeout=15)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        print(f"[Ошибка GitHub API] Не удалось получить список файлов из {owner}/{repo}: {e}")
        return sourse_list

    existing_sources = {item[0] for item in sourse_list}
    valid_extensions = (".m3u", ".m3u8")

    for item in data.get("tree", []):
        # Берем только файлы (type == "blob"), игнорируя папки ("tree")
        if item.get("type") == "blob":
            file_path = item.get("path", "")
            file_name = file_path.split("/")[-1]

            # Пропускаем исключенные файлы (например, выходной файл скрипта)
            if file_name in exclude_files:
                continue

            if file_name.lower().endswith(valid_extensions):
                # Формируем прямую ссылку на сырой файл (raw)
                raw_url = f"https://githubusercontent.com{owner}/{repo}/{branch}/{file_path}"

                if raw_url not in existing_sources:
                    # Автоопределение языка по имени файла
                    name_upper = file_name.upper()
                    if "EN" in name_upper or "ENG" in name_upper:
                        lang = "EN"
                    elif "UA" in name_upper or "UKR" in name_upper:
                        lang = "UA"
                    elif "RU" in name_upper or "RUS" in name_upper:
                        lang = "RU"
                    else:
                        lang = default_lang

                    sourse_list.append((raw_url, lang))
                    existing_sources.add(raw_url)

    return sourse_list


# --- Пример использования ---
SOURSE = [
    ("https://example.com", "RU"),
]

# Дополняем список файлами из репозитория camolenick/My_IPTV
SOURSE = SORFE_UNIT(SOURSE, exclude_files={"my_channels.m3u", "2067_First.m3u"})

for url, lang in SOURSE:
    print(f"[{lang}] {url}")

def log(msg):
    print(msg)
    log_lines.append(msg)


def clean_display_title(raw_title, lang="RU"):
    """Очищает отображаемое название канала для точного распознавания EPG в плеере."""
    title = raw_title.strip()
    # Убираем префиксы стран/провайдеров в начале: "RU: ", "UA | ", "[RU] "
    title = re.sub(
        r"^(\[?[A-Z]{2,3}\]?\s*[:|\-]\s*)", "", title, flags=re.IGNORECASE
    )
    # Убираем любые пометки в квадратных и круглых скобках: [1080p], (Geo-blocked), [Not 24/7]
    title = re.sub(r"\s*[\[\(][^\]\)]*[\]\)]", "", title)
    # Убираем технические хвосты качества и региона в конце названия
    title = re.sub(
        r"\s+\b(hd|fhd|uhd|4k|sd|hq|orig|original|ru|ua|by|kz)\b$",
        "",
        title,
        flags=re.IGNORECASE,
    )
    # Схлопываем двойные пробелы
    title = re.sub(r"\s{2,}", " ", title).strip()
    base_name = re.sub(r"\s{2,}", " ", title).strip() or raw_title.strip()
    if lang == "EN":
        return f"{base_name} (EN)"
    return base_name




def detect_category(channel_name_lower):
    for category_name, keywords in CATEGORIES.items():
        if any(kw in channel_name_lower for kw in keywords):
            return category_name
    return None


def format_extinf(extinf_line, group_name, clean_title):
    """Обновляет group-title и заменяет грязное название канала на очищенное."""
    cleaned_meta = re.sub(
        r'\s*group-title="[^"]*"', "", extinf_line, flags=re.IGNORECASE
    )
    if "," in cleaned_meta:
        meta_part, _ = cleaned_meta.split(",", 1)
        return f'{meta_part} group-title="{group_name}",{clean_title}'
    return cleaned_meta


def normalize_name(clean_title):
    """Создает ключ для поиска дубликатов на основе уже очищенного имени."""
    name_lower = clean_title.lower()
    name_lower = re.sub(r"\b(\+1|\+2|\+3|\+4|\+7)\b", "", name_lower)
    key = re.sub(r"[^a-zа-я0-9]", "", name_lower)
    return key or name_lower

def make_dedup_key(title, lang_code):
    low = re.sub(r"\b\+\d\b", "", title.lower())
    clean = re.sub(r"[^a-zа-я0-9]", "", low) or low
    return f"{clean}_{lang_code.lower()}"

    
def is_allowed_language(meta_line, raw_label):
    tag_match = re.search(r'tvg-language="([^"]+)"', meta_line, re.I)
    if tag_match:
        found = {x.strip().lower() for x in re.split(r"[,;/]", tag_match.group(1))}
        if not found & {"russian", "ukrainian", "english", "rus", "ukr", "eng", "ru", "ua", "en"}:
            return False

    other_langs = r"(?:^|[\[\(\|\s])(?:TR|ES|FR|DE|IT|PL|AR|RO|BG|PT|NL|GR|CZ|SK|HU|CN|JP|KR|IN|HI|FA|AZ|UZ|KZ)(?:[\]\)\|\s:\-]|$)"
    if re.search(other_langs, f"{meta_line} {raw_label}", re.I):
        return False

    if not re.match(r"^[a-zA-Zа-яА-ЯёЁіІїЇєЄґҐ0-9\s\+\-\&\/\(\)\[\]\|\:\.\!\*\,\_\'\"\#\@\%]+$", raw_label):
        return False

    return bool(re.search(r"[a-zA-Zа-яА-ЯёЁіІїЇєЄґҐ]", raw_label))

def detect_language(meta_line, raw_label, source_url=""):
    """Определяет язык канала (RU, UA или EN) по источнику, тегам или алфавиту."""
    src_lower = source_url.lower()
    if "rus.m3u" in src_lower:
        return "RU"
    if "ukr.m3u" in src_lower or ".ua/" in src_lower:
        return "UA"
    if "eng.m3u" in src_lower:
        return "EN"

    tag_match = re.search(r'tvg-language="([^"]+)"', meta_line, re.I)
    if tag_match:
        langs = {x.strip().lower() for x in re.split(r"[,;/]", tag_match.group(1))}
        if langs & {"ukrainian", "ukr", "ua"}:
            return "UA"
        if langs & {"russian", "rus", "ru"}:
            return "RU"
        if langs & {"english", "eng", "en"}:
            return "EN"

    combined = f"{meta_line} {raw_label}"
    if re.search(r"(?:^|[\[\(\|\s])(?:UA|UKR)(?:[\]\)\|\s:\-]|$)", combined, re.I):
        return "UA"
    if re.search(r"(?:^|[\[\(\|\s])(?:RU|RUS)(?:[\]\)\|\s:\-]|$)", combined, re.I):
        return "RU"
    if re.search(r"(?:^|[\[\(\|\s])(?:EN|ENG|US|UK)(?:[\]\)\|\s:\-]|$)", combined, re.I):
        return "EN"

    if re.search(r"[іІїЇєЄґҐ]", raw_label):
        return "UA"
    if re.search(r"[а-яА-ЯёЁ]", raw_label):
        return "RU"

    return "EN"



def parse_playlists(sources):
    candidates = []
    seen_urls = set()

    for src in sources:
        log(f"Чтение источника: {src}")
        content = ""
        try:
            if src.startswith("http"):
                resp = requests.get(src, timeout=15)
                resp.raise_for_status()
                content = resp.text
            else:
                with open(src, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
        except Exception as e:
            log(f"  [!] Пропуск источника {src}: {e}")
            continue

        lines = content.splitlines()
        for i in range(len(lines)):
            line = lines[i].strip()
            if line.startswith("#EXTINF:"):
                raw_title = line.split(",")[-1]
                if not is_allowed_language(line, raw_title):
                    continue
                lang = detect_language(line, raw_title, src)
                clean_title = clean_display_title(raw_title, lang)
                category = detect_category(clean_title.lower())

                if category and i + 1 < len(lines):
                    stream_url = lines[i + 1].strip()
                    if (
                        stream_url.startswith("http")
                        and stream_url not in seen_urls
                    ):
                        seen_urls.add(stream_url)
                        updated_extinf = format_extinf(
                            line, category, clean_title
                        )
                        candidates.append(
                            (updated_extinf, stream_url, category, clean_title, lang)
                        )
    return candidates


def check_stream_speed(item):
    extinf, stream_url, category, clean_title, lang = item
    headers = {"User-Agent": "VLC/3.0.18 LibVLC/3.0.18"}
    start_time = time.monotonic()
    try:
        with requests.get(
            stream_url, headers=headers, stream=True, timeout=TIMEOUT
        ) as r:
            if r.status_code == 200:
                chunk = next(r.iter_content(chunk_size=1024), None)
                if chunk:
                    elapsed = time.monotonic() - start_time
                    return (extinf, stream_url, elapsed, category, clean_title, lang)
    except Exception:
        pass
    return None


def main():
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    log(f"=== Запуск обновления: {now_utc} UTC ===")

    candidates = parse_playlists(SOURCES)
    log(f"Найдено кандидатов: {len(candidates)}")

    best_channels = {}

    if candidates:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=MAX_WORKERS
        ) as executor:
            results = executor.map(check_stream_speed, candidates)
            for res in results:
                if res is not None:
                     extinf, stream_url, speed, category, clean_title, lang = res
                     norm_key = make_dedup_key(clean_title, lang)
                     if (
                        norm_key not in best_channels
                        or speed < best_channels[norm_key][2]
                    ):
                        best_channels[norm_key] = (
                            extinf,
                            stream_url,
                            speed,
                            category,
                            clean_title,
                        )

    sorted_channels = sorted(
        best_channels.values(), key=lambda x: (x[3], x[4])
    )

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(f'#EXTM3U url-tvg="{EPG_URLS}" tvg-shift=0\n')
        for extinf, stream_url, speed, category, clean_title in sorted_channels:
            f.write(f"{extinf}\n{stream_url}\n")
            log(f"[OK | {speed:.2f}с] [{category}] {clean_title}")

    log(f"\nГотово! Сохранено уникальных рабочих каналов: {len(sorted_channels)}")

    with open(LOG_FILE, "w", encoding="utf-8") as lf:
        lf.write("\n".join(log_lines))


if __name__ == "__main__":
    main()
