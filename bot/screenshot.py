
import os, time
from pathlib import Path

def screenshot_url(url: str) -> str:
    """
    Делает полноразмерный скриншот страницы в файл и возвращает путь.
    Использует Playwright + Chromium (предварительно ставится в workflow).
    """
    try:
        from playwright.sync_api import sync_playwright
        outdir = Path("shots")
        outdir.mkdir(exist_ok=True)
        fname = outdir / f"shot_{int(time.time())}.png"
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width":1280,"height":2000})
            page = context.new_page()
            page.goto(url, timeout=30000, wait_until="networkidle")
            # Прокрутка к началу поста для Nitter/Telegram
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(fname), full_page=True)
            browser.close()
        return str(fname)
    except Exception as e:
        print("screenshot failed:", e)
        return None
