import concurrent.futures
from datetime import datetime
import re
import time
import requests

# 1. Источники (локальные файлы репозитория + полные рабочие ссылки)
BASE_IO = "https://iptv-org." + "github.io/iptv"
BASE_RAW = "https://raw." + "githubusercontent.com"

SOURCES = [
    "261212_1165_Full",
    "3453_filtered_playlist.m3u",
    "2965_filtered_playlist.m3u",
    "1102_filtered_playlist.m3u",
    f"{BASE_IO}/index.m3u",
    f"{BASE_IO}/languages/rus.m3u",
    f"{BASE_IO}/languages/ukr.m3u",
    f"{BASE_IO}/categories/documentary.m3u",
    f"{BASE_RAW}/Free-TV/IPTV/master/playlist.m3u8",
]

# 2. Ссылки на EPG (телепрограмму) для заголовка #EXTM3U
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
        "amedia",
        "antenna",
        "cinema",
        "kino zal"
    ],
}

OUTPUT_FILE = "my_channels.m3u"
LOG_FILE = "update.log"
TIMEOUT = 4
MAX_WORKERS = 25

log_lines = []


def log(msg):
    """Выводит сообщение в консоль Actions и сохраняет в список для файла update.log."""
    print(msg)
    log_lines.append(msg)


def detect_category(channel_name_lower):
    for category_name, keywords in CATEGORIES.items():
        if any(kw in channel_name_lower for kw in keywords):
            return category_name
    return None


def set_group_title(extinf_line, group_name):
    """Меняет только group-title, сохраняя tvg-id, tvg-logo и остальные теги для EPG."""
    cleaned = re.sub(
        r'\s*group-title="[^"]*"', "", extinf_line, flags=re.IGNORECASE
    )
    if "," in cleaned:
        meta_part, title_part = cleaned.split(",", 1)
        return f'{meta_part} group-title="{group_name}",{title_part}'
    return cleaned


def normalize_name(extinf_line):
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
    log(
        f"=== Запуск обновления: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC ==="
    )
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

    sorted_channels = sorted(
        best_channels.values(),
        key=lambda x: (x[3], x[0].split(",")[-1].strip()),
    )

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        # Записываем заголовок с привязанной телепрограммой (EPG)
        f.write(f'#EXTM3U url-tvg="{EPG_URLS}" tvg-shift=0\n')
        for extinf, stream_url, speed, category in sorted_channels:
            f.write(f"{extinf}\n{stream_url}\n")
            log(
                f"[OK | {speed:.2f}с] [{category}] {extinf.split(',')[-1].strip()}"
            )

    log(f"\nГотово! Сохранено уникальных рабочих каналов: {len(sorted_channels)}")

    # Сохраняем лог в файл репозитория
    with open(LOG_FILE, "w", encoding="utf-8") as lf:
        lf.write("\n".join(log_lines))


if __name__ == "__main__":
    main()

