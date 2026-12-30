
import os
import json
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
 
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
PERPLEXITY_API_KEY = os.environ.get("PERPLEXITY_API_KEY")
 
BD_TZ = timezone(timedelta(hours=6))
 
# Perplexity ব্যর্থ হলে ব্যবহারের জন্য বিকল্প ফিড
BD_RSS = "https://news.google.com/rss?hl=bn&gl=BD&ceid=BD:bn"
WORLD_RSS = "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en"
 
SCHEMA = {
    "type": "object",
    "properties": {
        "news": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "url": {"type": "string"},
                },
                "required": ["title", "summary", "url"],
            },
        }
    },
    "required": ["news"],
}
 
 
def ask_perplexity(topic):
    """Perplexity Agent API দিয়ে গত ২৪ ঘণ্টার শীর্ষ খবর আনে।"""
    now = datetime.now(BD_TZ).strftime("%d %B %Y, %H:%M")
    payload = {
        "effort": "fast",
        "input": (
            f"এখন বাংলাদেশ সময় {now}। ওয়েবে খুঁজে গত ২৪ ঘণ্টার {topic} দাও। "
            "গুরুত্ব অনুযায়ী ৫ থেকে ১০টি ভিন্ন ঘটনা বেছে নাও, বিভিন্ন নির্ভরযোগ্য সংবাদমাধ্যম থেকে। "
            "শিরোনাম ও এক বাক্যের সারসংক্ষেপ বাংলায় লেখো। "
            "url হিসেবে শুধু তোমার সার্চ ফলাফলের আসল লিংক দাও।"
        ),
        "tools": [{"type": "web_search", "filters": {"search_recency_filter": "day"}}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "news_list", "schema": SCHEMA},
        },
    }
    req = urllib.request.Request(
        "https://api.perplexity.ai/v1/agent",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {PERPLEXITY_API_KEY}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
 
    text, real_urls = "", set()
    for block in data.get("output", []):
        if block.get("type") == "search_results":
            real_urls.update(r.get("url") for r in block.get("results", []))
        elif block.get("type") == "message":
            for part in block.get("content", []):
                if part.get("type") == "output_text":
                    text += part.get("text", "")
 
    news = json.loads(text)["news"][:10]
    if not news:
        raise ValueError("Perplexity কোনো খবর দেয়নি")
    # সার্চ ফলাফলে নেই এমন (বানানো হতে পারে) লিংক বাদ
    for item in news:
        if item["url"] not in real_urls:
            item["url"] = ""
    return news
 
 
def fetch_rss(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        root = ET.fromstring(resp.read())
    return [
        {"title": i.findtext("title", "").strip(), "summary": "", "url": i.findtext("link", "").strip()}
        for i in root.findall("./channel/item")[:10]
    ]
 
 
def section(heading, topic, rss_url):
    lines = ["", f"<b>{heading}</b>"]
    try:
        if not PERPLEXITY_API_KEY:
            raise ValueError("PERPLEXITY_API_KEY সেট করা নেই")
        news = ask_perplexity(topic)
    except Exception as e:
        print("Perplexity error:", e)
        lines.append("<i>Perplexity থেকে আনা যায়নি, তাই Google News দেখানো হচ্ছে।</i>")
        try:
            news = fetch_rss(rss_url)
        except Exception as rss_error:
            print("RSS error:", rss_error)
            return lines + ["খবর লোড করা যায়নি।"]
 
    for n, item in enumerate(news, 1):
        title = html.escape(item["title"])
        if item["url"].startswith("http"):
            title = f'<a href="{html.escape(item["url"])}">{title}</a>'
        lines.append(f"{n}. {title}")
        if item["summary"]:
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
        data = urllib.parse.urlencode({
            "chat_id": TELEGRAM_CHAT_ID,
            "text": part,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }).encode("utf-8")
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=15) as resp:
            resp.read()
 
 
if __name__ == "__main__":
    send_telegram_message(build_message())
    print("✅ নিউজ পাঠানো হয়েছে")
 
