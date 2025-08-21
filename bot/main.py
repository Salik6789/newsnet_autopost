
import os, time, re, json, hashlib, sqlite3, asyncio, html, textwrap
from datetime import datetime, timezone
import feedparser, requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse
from telegram import Bot, ParseMode, InputMediaPhoto
from summarize_translate import smart_summarize_ru
from screenshot import screenshot_url

# === Настройки через переменные окружения ===
BOT_TOKEN = os.environ.get("BOT_TOKEN")  # токен конкретного бота
CHAT_ID = os.environ.get("CHAT_ID")      # общий чат (цифра, обычно -100...)
CATEGORY = os.environ.get("CATEGORY", "world")  # какая категория сейчас запускается
CONFIG_PATH = os.environ.get("CONFIG_PATH", "config.yaml")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY")  # опционально

assert BOT_TOKEN and CHAT_ID, "Нужно задать BOT_TOKEN и CHAT_ID"

# === Простая БД для дедупликации ===
DB_PATH = "state.sqlite"
conn = sqlite3.connect(DB_PATH)
conn.execute("CREATE TABLE IF NOT EXISTS seen (hash TEXT PRIMARY KEY, ts INT)")

def already_seen(h):
    row = conn.execute("SELECT 1 FROM seen WHERE hash=?",(h,)).fetchone()
    return row is not None

def remember(h):
    conn.execute("INSERT OR IGNORE INTO seen(hash, ts) VALUES (?,?)", (h, int(time.time())))
    conn.commit()

# === Утилиты ===
def load_yaml(path):
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

CFG = load_yaml(CONFIG_PATH)
CAT = CFG["categories"][CATEGORY]
SOURCES = CAT["sources"]
URGENT = [s.lower() for s in CAT.get("urgent_keywords", [])]
FOOTER = CAT.get("footer_text","").strip()

NITTER = CFG.get("nitter_profiles", [])
TG_PAGES = CFG.get("telegram_pages", [])

# === Лёгкая проверка срочности ===
def is_urgent(title, text):
    hay = f"{title} {text}".lower()
    return any(k in hay for k in URGENT)

# === Добыча контента из разных источников ===
def parse_rss(url):
    d = feedparser.parse(url)
    items = []
    for e in d.entries[:10]:
        link = e.get("link","")
        title = e.get("title","").strip()
        summary = BeautifulSoup(e.get("summary",""), "html.parser").get_text(" ").strip()
        published = e.get("published","") or e.get("updated","")
        items.append({
            "title": title,
            "summary": summary,
            "link": link,
            "published": published,
            "source": url
        })
    return items

def parse_nitter_rss(url):
    try:
        d = feedparser.parse(url)
        out = []
        for e in d.entries[:10]:
            link = e.link  # обычно на nitter
            title = BeautifulSoup(e.title, "html.parser").get_text(" ").strip()
            summary = BeautifulSoup(e.summary, "html.parser").get_text(" ").strip()
            out.append({
                "title": title,
                "summary": summary,
                "link": link,
                "published": e.get("published",""),
                "source": url
            })
        return out
    except Exception as e:
        print("nitter parse error:", e)
        return []

def parse_tg_public(url):
    # Берём HTML страницы t.me/s/<channel>, вытягиваем последний пост (текст + ссылку)
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent":"Mozilla/5.0"})
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        posts = soup.select(".tgme_widget_message_wrap")
        out = []
        for p in posts[-5:]:
            text_el = p.select_one(".tgme_widget_message_text")
            if not text_el: 
                continue
            text = text_el.get_text(" ").strip()
            # ссылка на пост, если есть
            a = p.select_one("a.tgme_widget_message_date")
            link = a["href"] if a and a.has_attr("href") else url
            out.append({
                "title": "Пост в Telegram",
                "summary": text[:500],
                "link": link,
                "published": "",
                "source": url
            })
        return out
    except Exception as e:
        print("tg parse error:", e)
        return []

def hash_item(item):
    s = (item.get("title","") + item.get("link","") + item.get("summary","")).encode("utf-8")
    return hashlib.sha256(s).hexdigest()

# === Подготовка медиа (картинка/скрин) ===
def find_image_for(link):
    try:
        r = requests.get(link, timeout=20, headers={"User-Agent":"Mozilla/5.0"})
        soup = BeautifulSoup(r.text, "html.parser")
        # пробуем og:image
        og = soup.find("meta", property="og:image")
        if og and og.get("content"):
            return og["content"]
        # пробуем первое изображение
        img = soup.find("img")
        if img and img.get("src"):
            return img["src"]
    except Exception as e:
        print("image lookup failed:", e)
    return None

def should_screenshot(link):
    host = urlparse(link).netloc.lower()
    return any(k in host for k in ["x.com","twitter.com","nitter.net","t.me"])

# === Формирование и отправка постов ===
def build_footer():
    if FOOTER:
        return f"\n\n{FOOTER}"
    else:
        return "\n\nЕщё больше постов — в канале. Подписывайтесь!"
    
async def post_item(bot, cat_title, item):
    title = item.get("title","").strip()
    text = item.get("summary","").strip()
    link = item.get("link","").strip()

    # Пересказ + перевод
    summary_ru = smart_summarize_ru(f"{title}. {text}")
    urgent = is_urgent(title, summary_ru)

    # Эмодзи
    prefix = "⚡⚡ " if urgent else "📰 "
    # Можно добавить другие: 🔥💥🚨🛑🧵🛰️🏟️🎮🔒🤖

    # Формируем подпись
    if title and len(title) < 160:
        caption = f"{prefix}<b>{html.escape(title)}</b>\n{html.escape(summary_ru)}{build_footer()}"
    else:
        caption = f"{prefix}{html.escape(summary_ru)}{build_footer()}"

    media_url = None
    if should_screenshot(link):
        media_path = screenshot_url(link)
        if media_path:
            await bot.send_photo(chat_id=CHAT_ID, photo=open(media_path,"rb"), caption=caption, parse_mode=ParseMode.HTML)
            return
    # иначе пробуем взять картинку
    media_url = find_image_for(link)
    if media_url:
        await bot.send_photo(chat_id=CHAT_ID, photo=media_url, caption=caption, parse_mode=ParseMode.HTML)
    else:
        caption += f"\nИсточник: {link}"
        await bot.send_message(chat_id=CHAT_ID, text=caption, parse_mode=ParseMode.HTML, disable_web_page_preview=False)

async def main():
    bot = Bot(BOT_TOKEN)
    cat_title = CAT["title"]
    items = []
    # RSS‑источники
    for src in SOURCES:
        if "t.me/s/" in src:
            items += parse_tg_public(src)
        elif "nitter.net" in src:
            items += parse_nitter_rss(src)
        else:
            items += parse_rss(src)

    # Доп. профили X через nitter и Telegram‑страницы (глобально)
    for n in NITTER:
        items += parse_nitter_rss(n)
    for t in TG_PAGES:
        items += parse_tg_public(t)

    # Отправляем свежие 1–3 найденных (не заспамить)
    sent = 0
    for it in sorted(items, key=lambda x: x.get("published",""), reverse=True):
        h = hash_item(it)
        if already_seen(h):
            continue
        try:
            await post_item(bot, cat_title, it)
            remember(h)
            sent += 1
            if sent >= 3:
                break
        except Exception as e:
            print("send failed:", e)

if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())
