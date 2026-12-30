import os
import json
import html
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
BD_RSS = "https://news.google.com/rss?hl=bn&gl=BD&ceid=BD:bn"
WORLD_RSS = "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en"

# JSON আউটপুটের কাঠামো
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "news": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "url": {"type": "STRING"},
                },
                "required": ["title", "summary", "url"],
            },
        }
    },
    "required": ["news"],
}


def ask_gemini(topic):
    """Gemini 2.5 Flash ও Google Search Grounding দিয়ে গত ২৪ ঘণ্টার শীর্ষ খবর আনে।"""
    now = datetime.now(BD_TZ).strftime("%d %B %Y, %H:%M")
    prompt = (
        f"এখন বাংলাদেশ সময় {now}। Google Search ব্যবহার করে গত ২৪ ঘণ্টার {topic} খুঁজে বের করো। "
        "গুরুত্ব অনুযায়ী ৫ থেকে ১০টি ভিন্ন ঘটনা বেছে নাও, বিভিন্ন নির্ভরযোগ্য সংবাদমাধ্যম থেকে (শুধু একটি বা দুটি পত্রিকায় সীমাবদ্ধ থাকবে না)। "
        "প্রতিটি খবরের শিরোনাম ও এক বাক্যের সারসংক্ষেপ সহজ বাংলায় লেখো। "
        "url হিসেবে শুধু সার্চ ফলাফলের আসল লিংক দাও। "
        "উত্তর শুধুমাত্র নিচের JSON ফরম্যাটে দাও, অন্য কোনো লেখা নয়:\n"
        '{"news": [{"title": "...", "summary": "...", "url": "https://..."}]}'
    )

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        # রিয়েল-টাইম ওয়েব সার্চের জন্য Google Search Grounding
        "tools": [{"google_search": {}}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
            "responseSchema": SCHEMA,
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

    # সার্চ গ্রাউন্ডিং থেকে আসল ইউআরএল সংগ্রহ (বানানো লিংক বাদ দেওয়ার জন্য)
    real_urls = set()
    grounding = candidate.get("groundingMetadata", {})
    for chunk in grounding.get("groundingChunks", []):
        web_uri = chunk.get("web", {}).get("uri")
        if web_uri:
            real_urls.add(web_uri)

    # কখনো কখনো JSON কোড ব্লকের ভেতর এলে তা পরিষ্কার করা
    if text.startswith("```"):
        text = text.strip("`").lstrip("json").strip()

    news = json.loads(text).get("news", [])[:10]
    if not news:
        raise ValueError("Gemini কোনো খবর দেয়নি")

    # আসল সার্চ রেজাল্টে না থাকা লিংক বাদ দেওয়া (যদি groundingChunks পাওয়া যায়)
    if real_urls:
        for item in news:
            if item.get("url") not in real_urls:
                item["url"] = ""

    return news


def fetch_rss(url):
    """বিকল্প হিসেবে Google News RSS থেকে খবর আনে।"""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        root = ET.fromstring(resp.read())
    return [
        {
            "title": i.findtext("title", "").strip(),
            "summary": "",
            "url": i.findtext("link", "").strip(),
        }
        for i in root.findall("./channel/item")[:10]
    ]


def section(heading, topic, rss_url):
    lines = ["", f"<b>{heading}</b>"]
    try:
        if not GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY সেট করা নেই")
        news = ask_gemini(topic)
    except Exception as e:
        print("Gemini error:", e)
        lines.append("<i>Gemini থেকে আনা যায়নি, তাই Google News দেখানো হচ্ছে।</i>")
        try:
            news = fetch_rss(rss_url)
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
    lines = [f"📰 <b>সংবাদ সংকলন ({today})</b>"]
    lines += section("🇧🇩 দেশীয় শীর্ষ খবর", "বাংলাদেশের প্রধান জাতীয় খবর", BD_RSS)
    lines += section("🌍 আন্তর্জাতিক শীর্ষ খবর", "বিশ্বের প্রধান আন্তর্জাতিক খবর", WORLD_RSS)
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
