import concurrent.futures
import re
import time
import requests

# 1. Источники (локальные файлы репозитория + полные ссылки на внешние агрегаторы)
SOURCES = [
    # Ваши локальные файлы из репозитория
    "261212_1165_Full",
    "3453_filtered_playlist.m3u",
    "2965_filtered_playlist.m3u",
    "1102_filtered_playlist.m3u",
    # Внешние открытые плейлисты (полные рабочие адреса)
    "https://github.io",
    "https://github.io",
    "https://github.io",
    "https://githubusercontent.com",
    "https://githubusercontent.com",
]

# 2. Правила категоризации: {Название папки в плеере: [ключевые слова]}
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
        "amedia",
        "antenna"
    ],
}

OUTPUT_FILE = "my_channels.m3u"
TIMEOUT = 4
MAX_WORKERS = 25


def detect_category(channel_name_lower):
    """Определяет категорию канала по списку ключевых слов."""
    for category_name, keywords in CATEGORIES.items():
        if any(kw in channel_name_lower for kw in keywords):
            return category_name
    return None


def set_group_title(extinf_line, group_name):
    """Заменяет существующий group-title или добавляет новый в строку #EXTINF."""
    # Удаляем старый атрибут group-title="..." если он есть
    cleaned = re.sub(
        r'\s*group-title="[^"]*"', "", extinf_line, flags=re.IGNORECASE
    )
    # Вставляем новый group-title сразу после #EXTINF:-1 (или #EXTINF:0)
    if "," in cleaned:
        meta_part, title_part = cleaned.split(",", 1)
        return f'{meta_part} group-title="{group_name}",{title_part}'
    return cleaned


def normalize_name(extinf_line):
    """Очищает название канала для поиска дубликатов."""
    raw_name = extinf_line.split(",")[-1].strip().lower()
    clean_name = re.sub(
        r"\b(hd|fhd|uhd|4k|sd|ru|ua|by|kz|orig|original|hq|\+1|\+2|\+3|\+4|\+7)\b",
        "",
        raw_name,
    )
    clean_name = re.sub(r"[^a-zа-я0-9]", "", clean_name)
    return clean_name or raw_name


def parse_playlists(sources):
    candidates = []
    seen_urls = set()

    for src in sources:
        print(f"Чтение источника: {src}")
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
            print(f"  [!] Пропуск источника {src}: {e}")
            continue

        lines = content.splitlines()
        for i in range(len(lines)):
            line = lines[i].strip()
            if line.startswith("#EXTINF:"):
                # Проверяем совпадение только по названию канала (после последней запятой)
                channel_title = line.split(",")[-1].lower()
                category = detect_category(channel_title)

                if category and i + 1 < len(lines):
                    stream_url = lines[i + 1].strip()
                    if (
                        stream_url.startswith("http")
                        and stream_url not in seen_urls
                    ):
                        seen_urls.add(stream_url)
                        updated_extinf = set_group_title(line, category)
                        candidates.append((updated_extinf, stream_url, category))

    return candidates


def check_stream_speed(item):
    extinf, stream_url, category = item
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
                    return (extinf, stream_url, elapsed, category)
    except Exception:
        pass
    return None


def main():
    candidates = parse_playlists(SOURCES)
    print(f"Найдено кандидатов: {len(candidates)}")

    best_channels = {}

    if candidates:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=MAX_WORKERS
        ) as executor:
            results = executor.map(check_stream_speed, candidates)
            for res in results:
                if res is not None:
                    extinf, stream_url, speed, category = res
                    norm_name = normalize_name(extinf)
                    if (
                        norm_name not in best_channels
                        or speed < best_channels[norm_name][2]
                    ):
                        best_channels[norm_name] = (
                            extinf,
                            stream_url,
                            speed,
                            category,
                        )

    # Сортируем сначала по названию категории, затем по названию канала
    sorted_channels = sorted(
        best_channels.values(),
        key=lambda x: (x[3], x[0].split(",")[-1].strip()),
    )

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for extinf, stream_url, speed, category in sorted_channels:
            f.write(f"{extinf}\n{stream_url}\n")
            print(
                f"[OK | {speed:.2f}с] [{category}] {extinf.split(',')[-1].strip()}"
            )

    print(
        f"\nГотово! Сохранено уникальных рабочих каналов: {len(sorted_channels)}"
    )


if __name__ == "__main__":
    main()
