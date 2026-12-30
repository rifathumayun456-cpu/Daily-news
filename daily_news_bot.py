import os
import json
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

# টেলিগ্রাম বট টোকেন এবং চ্যাট আইডি (GitHub Secrets বা এনভায়রনমেন্ট ভ্যারিয়েবল থেকে নেওয়া হবে)
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# ঐচ্ছিক: AI ফিল্টার ও সারসংক্ষেপের জন্য (যেকোনো একটি দিলেই হবে)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
PERPLEXITY_API_KEY = os.environ.get("PERPLEXITY_API_KEY")

# খাঁটি বাংলাদেশি জাতীয় খবরের জন্য নির্দিষ্ট মিডিয়ার Google News কুয়েরি
BD_NEWS_RSS = (
    "https://news.google.com/rss/search?"
    "q=site:prothomalo.com+OR+site:bdnews24.com+OR+site:banglanews24.com+OR+site:jugantor.com+OR+site:samakal.com"
    "&hl=bn&gl=BD&ceid=BD:bn"
)

# বিশ্বমানের আন্তর্জাতিক মিডিয়ার RSS
WORLD_NEWS_RSS = (
    "https://news.google.com/rss/search?"
    "q=site:reuters.com+OR+site:bbc.com+OR+site:aljazeera.com+OR+site:apnews.com+OR+site:nytimes.com"
    "&hl=en-US&gl=US&ceid=US:en"
)

def fetch_top_news(rss_url, limit=15):
    """নির্দিষ্ট RSS ফিড থেকে খবর সংগ্রহ করে।"""
    try:
        req = urllib.request.Request(
            rss_url,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            xml_data = response.read()

        root = ET.fromstring(xml_data)
        items = []
        for item in root.findall("./channel/item")[:limit]:
            title = item.findtext("title", "No Title").strip()
            link = item.findtext("link", "").strip()
            safe_title = html.escape(title)
            items.append((safe_title, link))
        return items
    except Exception as e:
        print(f"Error fetching news from {rss_url}: {e}")
        return []

def curate_with_ai(today_str, world_news, bd_news):
    """Perplexity বা Gemini API ব্যবহার করে ডুপ্লিকেট বাদ দিয়ে সেরা ৫+৫ খবর ও বাংলায় সাজায়।"""
    if not PERPLEXITY_API_KEY and not GEMINI_API_KEY:
        return None

    prompt = f"""আজকের তারিখ: {today_str}।
নিচের তালিকা থেকে:
১. "শীর্ষ ৫টি আন্তর্জাতিক খবর" অংশে শুধুমাত্র বিশ্বমানের আন্তর্জাতিক মিডিয়ার ৫টি গুরুত্বপূর্ণ ও ভিন্ন ভিন্ন খবর (বাংলা অনুবাদসহ) দাও।
২. "শীর্ষ ৫টি দেশীয় (বাংলাদেশ) খবর" অংশে শুধুমাত্র বাংলাদেশের নিজস্ব জাতীয় ৫টি গুরুত্বপূর্ণ খবর দাও (কোনো ভারতের আঞ্চলিক খবর বা আন্তর্জাতিক খবরের পুনরাবৃত্তি যেন না থাকে)।
প্রতিটি খবরের সাথে মূল লিংক HTML <a> ট্যাগে দাও।

আন্তর্জাতিক খবরের তালিকা:
{world_news}

বাংলাদেশি খবরের তালিকা:
{bd_news}

শুধু টেলিগ্রাম HTML ফরম্যাটে (<b>, <i>, <a>) চূড়ান্ত মেসেজটি দাও।"""

    if PERPLEXITY_API_KEY:
        try:
            url = "https://api.perplexity.ai/chat/completions"
            payload = {
                "model": "sonar",
                "messages": [{"role": "user", "content": prompt}]
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {PERPLEXITY_API_KEY}",
                    "Content-Type": "application/json"
                },
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"]
        except Exception as e:
            print("Perplexity API error:", e)

    if GEMINI_API_KEY:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}]
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as e:
            print("Gemini API error:", e)

    return None

def build_message():
    """বাংলাদেশ সময় অনুযায়ী শীর্ষ ৫টি আন্তর্জাতিক ও ৫টি দেশীয় খবরের মেসেজ তৈরি করে।"""
    bd_tz = timezone(timedelta(hours=6))
    today_str = datetime.now(bd_tz).strftime("%d %B, %Y")

    world_news_raw = fetch_top_news(WORLD_NEWS_RSS, limit=15)
    bd_news_raw = fetch_top_news(BD_NEWS_RSS, limit=15)

    # AI Key থাকলে AI দিয়ে কিউরেশন
    ai_message = curate_with_ai(today_str, world_news_raw, bd_news_raw)
    if ai_message:
        return ai_message

    # AI Key না থাকলে সরাসরি ফিল্টার করা শীর্ষ ৫টি খবর দেখাবে
    world_news = world_news_raw[:5]
    bd_news = bd_news_raw[:5]

    lines = [
        f"🌅 <b>দৈনিক সংবাদ সংকলন ({today_str})</b>",
        "<i>বিগত ২৪ ঘণ্টার শীর্ষ খবর</i>\n",
        "🌍 <b>শীর্ষ ৫টি আন্তর্জাতিক খবর (Global Media):</b>"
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
