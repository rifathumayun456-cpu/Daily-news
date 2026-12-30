import os
import json
import html
import re
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

# টেলিগ্রাম ও জেমিনাই এপিআই কী (GitHub Secrets থেকে নেওয়া হবে)
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

BD_TZ = timezone(timedelta(hours=6))

# Gemini কোনো কারণে ব্যর্থ হলে ব্যবহারের জন্য বিকল্প Google News RSS ফিড
BD_RSS = "https://news.google.com/rss/search?q=Bangladesh+when:1d&hl=bn&gl=BD&ceid=BD:bn"
WORLD_RSS = "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en"

# ভারতের আঞ্চলিক বাংলা পত্রিকাগুলো ব্লক করার তালিকা
BLOCKED_INDIAN_SOURCES = [
    "anandabazar", "abp ananda", "ei samay", "news18", "zee 24 ghanta",
    "sangbad pratidin", "bartaman", "kolkata", "west bengal", "hindustan times bangla",
    "tv9 bangla", "bangla hunt", "aaj tak bangla", "indian express", "the hindu"
]


def ask_gemini(topic):
    """Gemini 2.5 Flash ও Google Search Grounding দিয়ে গত ২৪ ঘণ্টার শীর্ষ খবর আনে।"""
    now = datetime.now(BD_TZ).strftime("%d %B %Y, %H:%M")
    prompt = (
        f"এখন বাংলাদেশ সময় {now}। Google Search ব্যবহার করে গত ২৪ ঘণ্টার {topic} খুঁজে বের করো। "
        "গুরুত্ব অনুযায়ী ৫ থেকে ৭টি ভিন্ন ঘটনা বেছে নাও, বিভিন্ন নির্ভরযোগ্য সংবাদমাধ্যম থেকে। "
        "বাংলাদেশের খবরের ক্ষেত্রে শুধুমাত্র বাংলাদেশের নিজস্ব পত্রিকা (যেমন: প্রথম আলো, bdnews24, Banglanews24, যুগান্তর, সমকাল, ইত্তেফাক, The Daily Star, Dhaka Tribune) থেকে খবর নেবে। ভারতের কোনো পত্রিকা (যেমন: আনন্দবাজার, এবিপি আনন্দ, এই সময়) ব্যবহার করবে না। "
        "প্রতিটি খবরের শিরোনাম ও এক বাক্যের সারসংক্ষেপ সহজ বাংলায় লেখো। "
        "উত্তর শুধুমাত্র নিচের JSON ফরম্যাটে দাও, অন্য কোনো লেখা বা ব্যাখ্যা নয়:\n"
        '{"news": [{"title": "...", "summary": "...", "url": "https://..."}]}'
    )

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    )

    # Search Grounding এর সাথে responseSchema না রেখে সরাসরি JSON চাওয়া হচ্ছে (যাতে 400 এরর না আসে)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": {
            "temperature": 0.2,
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    candidate = data.get("candidates", [{}])[0]
    parts = candidate.get("content", {}).get("parts", [])
    text = "".join(part.get("text", "") for part in parts).strip()

    # টেক্সট থেকে JSON অংশটি বের করে নেওয়া
    json_match = re.search(r'\{[\s\S]*\}', text)
    if not json_match:
        raise ValueError("Gemini থেকে সঠিক JSON পাওয়া যায়নি")

    news = json.loads(json_match.group(0)).get("news", [])[:7]
    if not news:
        raise ValueError("Gemini কোনো খবর দেয়নি")

    return news


def fetch_rss(url, filter_indian=False):
    """বিকল্প হিসেবে Google News RSS থেকে খবর আনে এবং ভারতের পত্রিকা ফিল্টার করে।"""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        root = ET.fromstring(resp.read())

    items = []
    for i in root.findall("./channel/item"):
        title = i.findtext("title", "").strip()
        link = i.findtext("link", "").strip()
        if filter_indian:
            title_lower = title.lower()
            if any(bad in title_lower for bad in BLOCKED_INDIAN_SOURCES):
                continue
        items.append({"title": title, "summary": "", "url": link})
        if len(items) >= 7:
            break
    return items


def section(heading, topic, rss_url, filter_indian=False):
    lines = ["", f"<b>{heading}</b>"]
    try:
        if not GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY সেট করা নেই")
        news = ask_gemini(topic)
    except Exception as e:
        print("Gemini error:", e)
        lines.append("<i>(বিকল্প হিসেবে Google News থেকে আনা হয়েছে)</i>")
        try:
            news = fetch_rss(rss_url, filter_indian=filter_indian)
        except Exception as rss_error:
            print("RSS error:", rss_error)
            return lines + ["খবর লোড করা যায়নি।"]

    for n, item in enumerate(news, 1):
        title = html.escape(item["title"])
        if item.get("url", "").startswith("http"):
            title = f'<a href="{html.escape(item["url"])}">{title}</a>'
        lines.append(f"{n}. {title}")
        if item.get("summary"):
            lines.append(html.escape(item["summary"]))
    return lines


def build_message():
    today = datetime.now(BD_TZ).strftime("%d %B, %Y")
    lines = [f"📰 <b>দৈনিক সংবাদ সংকলন ({today})</b>"]
    lines += section("🇧🇩 দেশীয় শীর্ষ খবর", "বাংলাদেশের প্রধান জাতীয় খবর", BD_RSS, filter_indian=True)
    lines += section("🌍 আন্তর্জাতিক শীর্ষ খবর", "বিশ্বের প্রধান আন্তর্জাতিক খবর", WORLD_RSS, filter_indian=False)
    return "\n".join(lines)


def split_message(text, limit=3800):
    """টেলিগ্রামের দৈর্ঘ্যসীমার জন্য লাইন ধরে ভাগ করে।"""
    parts, current = [], ""
    for line in text.split("\n"):
        if current and len(current) + len(line) + 1 > limit:
            parts.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    return parts + [current]


def send_telegram_message(text):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        raise ValueError("TELEGRAM_BOT_TOKEN বা TELEGRAM_CHAT_ID সেট করা হয়নি!")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    for part in split_message(text):
        data = urllib.parse.urlencode(
            {
                "chat_id": TELEGRAM_CHAT_ID,
                "text": part,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }
        ).encode("utf-8")
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=15) as resp:
            resp.read()


if __name__ == "__main__":
    send_telegram_message(build_message())
    print("✅ নিউজ পাঠানো হয়েছে")
