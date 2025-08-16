import os
import re
import json
import time
import signal
from typing import Optional, Tuple, List
import cloudscraper
from bs4 import BeautifulSoup

# Конфигурация
BASE_URL = "https://feed.bithumb.com/notice"
LISTING_URL = f"{BASE_URL}?category=9&page=1"
DETAIL_URL = f"{BASE_URL}/{{id}}"
STATE_PATH = os.path.join(os.path.dirname(__file__), "state.json")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
SCAN_RANGE = 100  # Количество проверяемых уведомлений
DEFAULT_START_ID = 1649398  # Стартовый ID уведомления

# Флаг для graceful shutdown
is_running = True

def handle_interrupt(signum, frame):
    global is_running
    print("\nПолучен сигнал прерывания, завершаю работу...")
    is_running = False

def load_app_state() -> dict:
    default_state = {
        "last_notice_id": DEFAULT_START_ID,
        "processed_ids": [],
        "last_token": None,
        "last_update": None,
        "scan_position": DEFAULT_START_ID
    }
    
    try:
        if os.path.exists(STATE_PATH):
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                saved_state = json.load(f)
                # Объединяем с дефолтными значениями
                return {**default_state, **saved_state}
    except Exception as e:
        print(f"Ошибка загрузки состояния: {e}")
    
    return default_state

def save_app_state(state: dict):
    try:
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Ошибка сохранения состояния: {e}")

def setup_scraper():
    try:
        return cloudscraper.create_scraper(
            browser={
                'browser': 'chrome',
                'platform': 'windows',
                'mobile': False
            },
            delay=5  # Задержка между запросами
        )
    except Exception as e:
        print(f"Ошибка создания scraper: {e}")
        return None

def fetch_page_content(url: str):
    if not is_running:
        return None

    scraper = setup_scraper()
    if not scraper:
        return None

    try:
        response = scraper.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=15
        )
        response.raise_for_status()
        return BeautifulSoup(response.text, "html.parser")
    except Exception as e:
        print(f"Ошибка загрузки страницы {url}: {e}")
        return None

def extract_token(text: str):
    if not text:
        return None

    patterns = [
        r"[\u3131-\uD79D]+\(([A-Z0-9\-]{2,15})\)",  # Корейские символы(TOKEN)
        r"\(([A-Z0-9\-]{2,15})\)",  # (TOKEN)
        r"\b([A-Z]{3,8})\b.*(상장|마켓 추가|Listing)",  # TOKEN в тексте
        r"신규 ([A-Z0-9\-]{2,15}) 마켓 추가",  # Новый рынок TOKEN
        r"([A-Z0-9\-]{2,15}).*(거래|Trade) (시작|Open)",  # Торговля TOKEN
        r"Listing: ([A-Z0-9\-]{2,15})"  # Listing: TOKEN
    ]

    for pattern in patterns:
        matches = re.finditer(pattern, text, re.IGNORECASE)
        for match in matches:
            token = match.group(1)
            if token and 2 <= len(token) <= 15:  # Валидация длины
                return token.upper()
    return None

def get_notice_ids():

    print("Загрузка списка уведомлений...")
    soup = fetch_page_content(LISTING_URL)
    if not soup:
        return []

    ids = []
    for link in soup.select("a.notice-item[href*='/notice/']"):
        try:
            notice_id = int(link["href"].split("/notice/")[1].split("/")[0])
            ids.append(notice_id)
        except (ValueError, IndexError):
            continue

    return sorted(ids, reverse=True)

def process_single_notice(notice_id: int):
    if not is_running:
        return None

    print(f"Проверяю уведомление #{notice_id}...")
    notice_page = fetch_page_content(DETAIL_URL.format(id=notice_id))
    if not notice_page:
        return None

    title = notice_page.title.get_text(strip=True) if notice_page.title else ""
    content = notice_page.get_text(" ", strip=True)
    
    # Сначала проверяем заголовок, затем весь текст
    token = extract_token(title) or extract_token(content)
    
    if token:
        print(f"Найден токен в уведомлении #{notice_id}: {token}")
        return (token, notice_id, title)
    
    return None

def scan_notice_range(start_id: int, count: int):
    state = load_app_state()
    processed = set(state["processed_ids"])
    
    for nid in range(start_id, start_id - count, -1):
        if not is_running:
            save_app_state(state)
            return None
            
        if nid in processed:
            continue
            
        result = process_single_notice(nid)
        if result:
            return result
            
        processed.add(nid)
        state["processed_ids"] = list(processed)
        state["scan_position"] = nid
        
        if nid % 10 == 0:  # Периодическое сохранение
            save_app_state(state)
        
        time.sleep(0.5)
    
    save_app_state(state)
    return None

def main_scan_loop():
    # Настройка обработчиков сигналов
    signal.signal(signal.SIGINT, handle_interrupt)
    signal.signal(signal.SIGTERM, handle_interrupt)

    print("=== Сканер новых токенов Bithumb ===")
    state = load_app_state()

    # 1. Проверка страницы списка
    print("\nПроверяю страницу списка уведомлений...")
    notice_ids = get_notice_ids()
    
    if notice_ids:
        print(f"Найдено {len(notice_ids)} уведомлений")
        for nid in notice_ids:
            if not is_running:
                break
                
            if nid not in state["processed_ids"]:
                result = process_single_notice(nid)
                if result:
                    token, nid, title = result
                    print(f"\nНовый токен найден: {token} (ID: {nid})")
                    print(f"Заголовок: {title}")
                    
                    state.update({
                        "last_notice_id": nid,
                        "last_token": token,
                        "last_update": int(time.time())
                    })
                    save_app_state(state)
                    return
                
                state["processed_ids"].append(nid)
                save_app_state(state)
                time.sleep(0.5)

    # 2. Сканирование по ID
    last_id = max(state["scan_position"], DEFAULT_START_ID)
    print(f"\nСканирую уведомления начиная с #{last_id + 1}...")
    result = scan_notice_range(last_id + 1, SCAN_RANGE)
    
    if result:
        token, nid, title = result
        print(f"\nНайден новый токен: {token} (ID: {nid})")
        print(f"Заголовок: {title}")
        
        state.update({
            "last_notice_id": nid,
            "last_token": token,
            "last_update": int(time.time())
        })
        save_app_state(state)
    elif is_running:
        print("\nНовых токенов не обнаружено.")

if __name__ == "__main__":
    try:
        main_scan_loop()
    except Exception as e:
        print(f"Критическая ошибка: {e}")
    finally:
        if not is_running:
            print("Работа завершена по запросу пользователя")
        else:
            print("Сканирование завершено")