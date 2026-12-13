"""ตรวจว่าแพ็กเกจ "SEA Market ซื้อ 1 แถม 1" บน KKday กลับมาขายหรือยัง แล้วแจ้งเข้า Discord"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://www.kkday.com/th/product/2247-universal-studios-japan-ticket-osaka?groupOid=7"
KEYWORD = os.environ.get("KEYWORD", "SEA Market")  # ข้อความในชื่อแพ็กเกจที่เฝ้าดู
WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "")
STATE_FILE = Path("state.json")

JS_CHECK = """
(keyword) => {
  const el = [...document.body.querySelectorAll('*')]
    .find(e => e.children.length === 0 && e.textContent.includes(keyword));
  if (!el) return {found: false};
  const card = el.closest('.option-item') || el.parentElement;
  const t = card.innerText;
  const price = (t.match(/฿\\s*[\\d,]+/) || [null])[0];
  return {
    found: true,
    disabled: card.classList.contains('disabled'),
    soldOut: t.includes('สินค้าหมด'),
    hasSelect: /(^|\\n)เลือก(\\n|$)/.test(t),
    price: price,
    title: el.textContent.trim(),
  };
}
"""


def discord(msg: str) -> None:
    if not WEBHOOK:
        print("ไม่มี DISCORD_WEBHOOK, ข้อความ:", msg)
        return
    req = urllib.request.Request(
        WEBHOOK,
        data=json.dumps({"content": msg}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "kkday-usj-alert"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        print("Discord:", r.status)


def check() -> dict:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(
            locale="th-TH",
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 2000},
        )
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector(f"text={KEYWORD}", timeout=45000)
        except Exception:
            pass
        page.wait_for_timeout(3000)
        result = page.evaluate(JS_CHECK, KEYWORD)
        if not result.get("found"):
            # เก็บข้อมูลไว้ดูว่าหน้าเว็บที่ได้เป็นอะไร (เช่น ถูกบล็อก)
            result["debug_title"] = page.title()
            result["debug_url"] = page.url
            result["debug_text"] = page.evaluate("document.body.innerText.slice(0, 500)")
            page.screenshot(path="debug.png", full_page=False)
        browser.close()
        return result


def main() -> None:
    if os.environ.get("TEST_MESSAGE") == "true":
        discord("✅ ทดสอบ: ระบบเฝ้าดู USJ ซื้อ 1 แถม 1 บน GitHub Actions เชื่อมกับ Discord แล้ว")

    prev = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {"status": "sold_out"}

    try:
        r = check()
    except Exception as e:
        r = {"found": False, "error": str(e)[:200]}
    print("ผลตรวจ:", r)

    if not r.get("found"):
        status = "error"
    elif not r["disabled"] and not r["soldOut"]:
        status = "available"
    else:
        status = "sold_out"

    # แจ้งเฉพาะตอนสถานะเปลี่ยน จะได้ไม่ส่งซ้ำทุกรอบ
    if status != prev.get("status"):
        if status == "available":
            price = f" ราคา {r['price']}" if r.get("price") else ""
            discord(f"🎢 @everyone แพ็กเกจ USJ ซื้อ 1 แถม 1 (SEA Market) บน KKday กลับมาให้เลือกแล้ว!{price}\n{URL}")
        elif status == "sold_out" and prev.get("status") == "available":
            discord("😢 แพ็กเกจ USJ ซื้อ 1 แถม 1 กลับไปขึ้น 'สินค้าหมด' แล้ว")
        elif status == "error":
            discord(f"⚠️ ตรวจหน้า KKday ไม่ได้ (หาแพ็กเกจ '{KEYWORD}' ไม่เจอ หรือเว็บบล็อก) จะลองใหม่รอบถัดไป\n{r.get('error', '')}")
        elif status == "sold_out" and prev.get("status") == "error":
            discord("✅ กลับมาตรวจได้ตามปกติแล้ว (ยังขึ้นสินค้าหมดอยู่)")

    STATE_FILE.write_text(json.dumps({"status": status}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
    sys.exit(0)
