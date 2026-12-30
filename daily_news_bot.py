import os
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

# টেলিগ্রাম বট টোকেন এবং চ্যাট আইডি (GitHub Secrets বা এনভায়রনমেন্ট ভ্যারিয়েবল থেকে নেওয়া হবে)
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# Google News RSS ফিড URL (বিগত ২৪ ঘণ্টার খবর পাওয়ার জন্য)
BD_NEWS_RSS = "https://news.google.com/rss?hl=bn&gl=BD&ceid=BD:bn"
WORLD_NEWS_RSS = "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en"

def fetch_top_news(rss_url, limit=5):
    """নির্দিষ্ট RSS ফিড থেকে শীর্ষ খবরগুলো (শিরোনাম ও লিংক) সংগ্রহ করে।"""
    try:
        req = urllib.request.Request(
            rss_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; DailyNewsAgent/1.0)"}
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            xml_data = response.read()

        root = ET.fromstring(xml_data)
        items = []
        for item in root.findall("./channel/item")[:limit]:
            title = item.findtext("title", "No Title").strip()
            link = item.findtext("link", "").strip()
            # HTML এস্কেপিং যাতে টেলিগ্রাম মেসেজ পার্সিং এরর না হয়
            safe_title = html.escape(title)
            items.append((safe_title, link))
        return items
    except Exception as e:
        print(f"Error fetching news from {rss_url}: {e}")
        return []

def build_message():
    """বাংলাদেশ সময় অনুযায়ী শীর্ষ ৫টি আন্তর্জাতিক ও ৫টি দেশীয় খবরের মেসেজ তৈরি করে।"""
    bd_tz = timezone(timedelta(hours=6))
    today_str = datetime.now(bd_tz).strftime("%d %B, %Y")

    world_news = fetch_top_news(WORLD_NEWS_RSS, limit=5)
    bd_news = fetch_top_news(BD_NEWS_RSS, limit=5)

    lines = [
        f"🌅 <b>দৈনিক সংবাদ সংকলন ({today_str})</b>",
        "<i>বিগত ২৪ ঘণ্টার শীর্ষ খবর</i>\n",
        "🌍 <b>শীর্ষ ৫টি আন্তর্জাতিক খবর:</b>"
    ]

    if world_news:
        for i, (title, link) in enumerate(world_news, 1):
            lines.append(f"{i}. <a href='{link}'>{title}</a>")
    else:
        lines.append("আন্তর্জাতিক খবর লোড করতে সমস্যা হয়েছে।")

    lines.append("\n🇧🇩 <b>শীর্ষ ৫টি দেশীয় (বাংলাদেশ) খবর:</b>")

    if bd_news:
        for i, (title, link) in enumerate(bd_news, 1):
            lines.append(f"{i}. <a href='{link}'>{title}</a>")
    else:
        lines.append("দেশীয় খবর লোড করতে সমস্যা হয়েছে।")

    lines.append("\n🤖 <i>Powered by Nexus Daily News Agent</i>")
    return "\n".join(lines)

def send_telegram_message(text):
    """Telegram Bot API ব্যবহার করে মেসেজ পাঠায়।"""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        raise ValueError("TELEGRAM_BOT_TOKEN বা TELEGRAM_CHAT_ID সেট করা হয়নি!")

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    data = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")

    with urllib.request.urlopen(req, timeout=15) as response:
        result = response.read().decode("utf-8")
        print("Telegram API Response:", result)

if __name__ == "__main__":
    message = build_message()
    send_telegram_message(message)
    print("✅ ডেইলি নিউজ সফলভাবে টেলিগ্রামে পাঠানো হয়েছে!")
