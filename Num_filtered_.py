from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import sys
import urllib.error
import urllib.request
from colorama import Fore, Style, init

init(autoreset=True)

CONFIG_FILE = "iptv_config.json"


def load_config():
    """Завантажує збережені налаштування з JSON-файлу."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            print(Fore.YELLOW + "Попередження: файл конфігу пошкоджено, буде створено новий.")
    return None


def save_config(config_data):
    """Зберігає поточні налаштування у JSON-файл."""
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config_data, f, ensure_ascii=False, indent=4)
    print(Fore.CYAN + f"Налаштування збережено у '{CONFIG_FILE}'.")


def fetch_playlist_lines(source):
    """Завантажує рядки плейлиста з URL або локального файлу."""
    if source.startswith(("http://", "https://")):
        print(Fore.CYAN + "Завантаження плейлиста за посиланням...")
        req = urllib.request.Request(
            source,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                content = response.read().decode("utf-8", errors="replace")
                return content.splitlines(keepends=True)
        except Exception as e:
            print(Fore.RED + f"Помилка завантаження за URL: {e}")
            return None
    else:
        print(Fore.CYAN + f"Читання локального файлу '{source}'...")
        try:
            with open(source, "r", encoding="utf-8", errors="replace") as f:
                return f.readlines()
        except FileNotFoundError:
            print(Fore.RED + f"Помилка: Файл '{source}' не знайдено.")
            return None


def parse_m3u(lines):
    """Розбиває рядки M3U плейлиста на список каналів із метаданими."""
    channels = []
    header = "#EXTM3U\n"

    if lines and lines[0].startswith("#EXTM3U"):
        header = lines[0]

    current_info = []
    for line in lines:
        line_stripped = line.strip()
        if not line_stripped or line_stripped.startswith("#EXTM3U"):
            continue

        if line_stripped.startswith("#EXTINF:"):
            current_info = [line]
        elif line_stripped.startswith("#"):
            if current_info:
                current_info.append(line)
        else:
            if current_info:
                group = extract_group(current_info)
                name = extract_name(current_info)
                channels.append({
                    "name": name,
                    "group": group,
                    "url": line_stripped,
                    "lines": current_info + [line],
                })
                current_info = []

    return header, channels


def extract_group(info_lines):
    """Витягує назву тематичної групи."""
    for line in info_lines:
        match = re.search(r'group-title="([^"]*)"', line, re.IGNORECASE)
        if match and match.group(1).strip():
            return match.group(1).strip()

        if line.strip().startswith("#EXTGRP:"):
            grp = line.strip().split(":", 1)[1].strip()
            if grp:
                return grp
    return "Без групи"


def extract_name(info_lines):
    """Витягує відображувану назву каналу."""
    for line in info_lines:
        if line.strip().startswith("#EXTINF:"):
            parts = line.rsplit(",", 1)
            if len(parts) > 1:
                return parts[1].strip()
    return "Без назви"


def check_stream(channel, timeout=4):
    """Перевіряє, чи відповідає потік каналу (повертає True, якщо робочий)."""
    url = channel["url"]
    if not url.startswith(("http://", "https://")):
        return True

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "VLC/3.0.18 LibVLC/3.0.18",
            "Range": "bytes=0-1024",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status in (200, 206):
                chunk = response.read(64)
                return len(chunk) > 0
            return False
    except Exception:
        return False


def filter_working_channels(channels, max_workers=20, timeout=4):
    """Багатопотокова перевірка всіх відфільтрованих каналів."""
    total = len(channels)
    print(
        Fore.CYAN
        + f"\nПеревірка працездатності {total} каналів (потоків: {max_workers})..."
    )

    working = []
    dead_count = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_idx = {
            executor.submit(check_stream, ch, timeout): idx
            for idx, ch in enumerate(channels)
        }

        results = [None] * total
        completed = 0

        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            is_alive = future.result()
            results[idx] = is_alive

            completed += 1
            if not is_alive:
                dead_count += 1

            sys.stdout.write(
                f"\rПеревірено: {completed}/{total} | "
                f"{Fore.GREEN}Робочих: {completed - dead_count}{Style.RESET_ALL} | "
                f"{Fore.RED}Неробочих: {dead_count}{Style.RESET_ALL}"
            )
            sys.stdout.flush()

    print()

    for idx, is_alive in enumerate(results):
        if is_alive:
            working.append(channels[idx])

    return working, dead_count
def configure_interactive():
    """Перший крок налаштування: вибір джерела плейлиста."""
    print(Fore.CYAN + "--- Налаштування джерела плейлиста ---")
    source = input(
        "Введіть URL-посилання (http://...) або ім'я файлу (Enter = Ish_playlist.m3u): "
    ).strip()
    if not source:
        source = "Ish_playlist.m3u"
    return source


def configure_filters(channels, source):
    """Інтерактивне налаштування фільтрів та перевірки потоків."""
    groups = {}
    for ch in channels:
        grp = ch["group"]
        groups[grp] = groups.get(grp, 0) + 1

    sorted_groups = sorted(groups.items(), key=lambda x: x[0].lower())

    print(Fore.GREEN + f"\nДоступні тематичні групи ({len(sorted_groups)}):\n")
    for idx, (grp_name, count) in enumerate(sorted_groups, 1):
        print(
            f"{Fore.YELLOW}{idx:2d}.{Style.RESET_ALL} {grp_name}"
            f" {Fore.LIGHTBLACK_EX}({count} кан.)"
        )

    print(
        Fore.CYAN
        + "\nВведіть номери груп через кому (напр. 1, 3) або 'all' для всіх:"
    )
    user_input = input("Ваш вибір: ").strip().lower()

    if user_input == "all":
        selected_groups = ["ALL"]
    else:
        try:
            selected_indices = [
                int(x.strip()) for x in user_input.split(",") if x.strip()
            ]
            selected_groups = [
                sorted_groups[i - 1][0]
                for i in selected_indices
                if 1 <= i <= len(sorted_groups)
            ]
        except ValueError:
            print(Fore.RED + "Помилка: потрібно вводити числа через кому або 'all'.")
            return None

    if not selected_groups:
        print(Fore.RED + "Не обрано жодної коректної групи.")
        return None

    print(Fore.CYAN + "\n--- Ключові слова у назві (Enter — пропустити) ---")
    inc_input = input("Залишити ТІЛЬКИ канали зі словами (через кому): ").strip()
    exc_input = input("ВИКЛЮЧИТИ канали зі словами (через кому): ").strip()

    include_words = [w.strip().lower() for w in inc_input.split(",") if w.strip()]
    exclude_words = [w.strip().lower() for w in exc_input.split(",") if w.strip()]

    print(Fore.CYAN + "\n--- Видалення дублікатів ---")
    print("1. За однаковим URL-посиланням")
    print("2. За однаковою назвою каналу")
    print("3. І за URL, і за назвою")
    print("0 (або Enter). Не видаляти дублікати")
    dup_choice = input("Ваш вибір: ").strip()
    if dup_choice not in {"1", "2", "3"}:
        dup_choice = "0"

    print(Fore.CYAN + "\n--- Перевірка каналів на працездатність (пінг) ---")
    ping_ans = (
        input("Перевіряти роботоздатність потоків перед збереженням? (y/n, Enter = y): ")
        .strip()
        .lower()
    )
    check_streams = ping_ans != "n"

    config = {
        "source": source,
        "output_file": "_filtered.m3u",
        "selected_groups": selected_groups,
        "include_words": include_words,
        "exclude_words": exclude_words,
        "duplicate_mode": dup_choice,
        "check_streams": check_streams,
        "ping_timeout": 4,
        "ping_threads": 20,
    }
    save_config(config)
    return config


def apply_filters(channels, config):
    """Застосовує правила фільтрації з конфігу."""
    selected_groups = set(config.get("selected_groups", []))
    include_words = [w.lower() for w in config.get("include_words", [])]
    exclude_words = [w.lower() for w in config.get("exclude_words", [])]
    dup_mode = config.get("duplicate_mode", "0")

    if "ALL" in selected_groups:
        filtered = channels
    else:
        filtered = [ch for ch in channels if ch["group"] in selected_groups]

    keyword_filtered = []
    for ch in filtered:
        name_lower = ch["name"].lower()
        if include_words and not any(w in name_lower for w in include_words):
            continue
        if exclude_words and any(w in name_lower for w in exclude_words):
            continue
        keyword_filtered.append(ch)

    if dup_mode not in {"1", "2", "3"}:
        return keyword_filtered, 0

    seen_urls = set()
    seen_names = set()
    unique_channels = []
    removed_dups = 0

    for ch in keyword_filtered:
        url_key = ch["url"]
        name_key = ch["name"].lower()

        is_dup = False
        if dup_mode in {"1", "3"} and url_key in seen_urls:
            is_dup = True
        if dup_mode in {"2", "3"} and name_key in seen_names:
            is_dup = True

        if is_dup:
            removed_dups += 1
        else:
            seen_urls.add(url_key)
            seen_names.add(name_key)
            unique_channels.append(ch)

    return unique_channels, removed_dups


def main():
    config = load_config()
    auto_mode = "--auto" in sys.argv

    if config and not auto_mode:
        print(Fore.YELLOW + f"Знайдено збережені налаштування ({CONFIG_FILE}):")
        print(f"  • Джерело: {config.get('source')}")
        print(f"  • Групи: {', '.join(config.get('selected_groups', []))}")
        print(f"  • Залишити слова: {', '.join(config.get('include_words', [])) or 'немає'}")
        print(f"  • Виключити слова: {', '.join(config.get('exclude_words', [])) or 'немає'}")
        print(f"  • Перевірка потоків (пінг): {'Так' if config.get('check_streams') else 'Ні'}")

        ans = (
            input(
                Fore.CYAN
                + "\nНатисніть Enter, щоб запустити, або 'n' для зміни налаштувань: "
            )
            .strip()
            .lower()
        )
        if ans == "n":
            config = None

    source = config["source"] if config else configure_interactive()
    lines = fetch_playlist_lines(source)

    if not lines:
        return

    header, channels = parse_m3u(lines)
    if not channels:
        print(Fore.YELLOW + "У плейлисті не знайдено жодного каналу.")
        return

    print(Fore.GREEN + f"Отримано каналів: {len(channels)}.")

    if not config:
        config = configure_filters(channels, source)
        if not config:
            return

    final_channels, removed_dups = apply_filters(channels, config)
    if removed_dups > 0:
        print(Fore.YELLOW + f"Видалено дублікатів: {removed_dups}")

    if not final_channels:
        print(Fore.RED + "\nПісля фільтрації не залишилося жодного каналу.")
        return

    print(
        Fore.LIGHTBLACK_EX
        + f"Кандидатів на збереження після фільтрів: {len(final_channels)}"
    )

    if config.get("check_streams", False):
        final_channels, dead_count = filter_working_channels(
            final_channels,
            max_workers=config.get("ping_threads", 20),
            timeout=config.get("ping_timeout", 4),
        )
        if not final_channels:
            print(Fore.RED + "\nЖоден із відфільтрованих каналів не відповідає.")
            return

    output_file = config.get("output_file", "_filtered.m3u")
    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    Num_channels = len(final_channels)
    output_file = f"{Num_channels}{output_file}" 
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(header)
        for ch in final_channels:
            f.writelines(ch["lines"])

    print(
        Fore.GREEN
        + Style.BRIGHT
        + f"\nГотово! Чистий плейлист збережено у '{output_file}'."
    )
    # print(f"Робочих каналів у файлі: {len(final_channels)}")
    print(f"У каталозі {os.getcwd()}")
    print(f"Робочих каналів у файлі: {Num_channels}\n")

if __name__ == "__main__":
    main()
