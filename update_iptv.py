import concurrent.futures
import re
import time
import requests

# 1. Источники (подключены локальные файлы из вашего репозитория + открытый плейлист)
SOURCES = [
    "261212_1165_Full",
    "3453_filtered_playlist.m3u",
    "2965_filtered_playlist.m3u",
    "1102_filtered_playlist.m3u",
    "https://github.io",
]

# 2. Ключевые слова (учтены опечатки и варианты написания)
KEYWORDS = ["antenna". "amedia", "tv1000", "viasat", "viassat", "discovery", "discavery", "viju"]

OUTPUT_FILE = "my_channels.m3u"
TIMEOUT = 4
MAX_WORKERS = 20

def normalize_name(extinf_line):
    raw_name = extinf_line.split(",")[-1].strip().lower()
    clean_name = re.sub(
        r"\b(hd|fhd|uhd|4k|sd|ru|ua|orig|original|\+2|\+4)\b", "", raw_name
    )
    clean_name = re.sub(r"[^a-zа-я0-9]", "", clean_name)
    return clean_name or raw_name

def parse_playlists(sources, keywords):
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
                if any(kw in line.lower() for kw in keywords):
                    if i + 1 < len(lines):
                        stream_url = lines[i + 1].strip()
                        if (
                            stream_url.startswith("http")
                            and stream_url not in seen_urls
                        ):
                            seen_urls.add(stream_url)
                            candidates.append((line, stream_url))

    return candidates

def check_stream_speed(item):
    extinf, stream_url = item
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
                    return (extinf, stream_url, elapsed)
    except Exception:
        pass
    return None

def main():
    candidates = parse_playlists(SOURCES, KEYWORDS)
    print(f"Найдено кандидатов: {len(candidates)}")

    best_channels = {}

    if candidates:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=MAX_WORKERS
        ) as executor:
            results = executor.map(check_stream_speed, candidates)
            for res in results:
                if res is not None:
                    extinf, stream_url, speed = res
                    norm_name = normalize_name(extinf)
                    if (
                        norm_name not in best_channels
                        or speed < best_channels[norm_name][2]
                    ):
                        best_channels[norm_name] = (extinf, stream_url, speed)

    sorted_channels = sorted(
        best_channels.values(), key=lambda x: x[0].split(",")[-1].strip()
    )

    # Файл создается всегда, даже если рабочих каналов пока 0
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for extinf, stream_url, speed in sorted_channels:
            f.write(f"{extinf}\n{stream_url}\n")
            print(f"[OK | {speed:.2f}с] {extinf.split(',')[-1].strip()}")

    print(
        f"\nГотово! Сохранено уникальных рабочих каналов: {len(sorted_channels)}"
    )

if __name__ == "__main__":
    main()
