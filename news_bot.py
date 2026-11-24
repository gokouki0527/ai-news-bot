"""
AIニュース要約ボット（LINE・友だち全員配信版／完全無料）
Google ニュースからAI関連の記事を集め、Gemini（無料枠）で要約して
公式アカウントの友だち全員に一斉送信（broadcast）します。
※ 無料枠は「人数 × 通数」で月200通まで。毎朝1通なら友だち6人まで無料枠内。
"""
import os
import time
import urllib.parse

import feedparser
import requests

# 集めたいキーワード（自由に変えてOK）
KEYWORDS = ["生成AI", "AIスタートアップ", "LLM"]
ARTICLES_PER_KEYWORD = 5

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
LINE_CHANNEL_ACCESS_TOKEN = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]
# broadcast版では LINE_USER_ID は不要（友だち全員が宛先になるため）


def fetch_articles():
    """Google ニュースのRSSから記事タイトルとリンクを集める"""
    articles, seen = [], set()
    for kw in KEYWORDS:
        q = urllib.parse.quote(f"{kw} when:1d")  # 直近1日分
        url = f"https://news.google.com/rss/search?q={q}&hl=ja&gl=JP&ceid=JP:ja"
        feed = feedparser.parse(url)
        for entry in feed.entries[:ARTICLES_PER_KEYWORD]:
            if entry.title not in seen:
                seen.add(entry.title)
                articles.append(f"- {entry.title}\n  {entry.link}")
    return articles


def summarize(articles):
    """Gemini（無料枠）に今日のAIニュースをまとめてもらう"""
    prompt = (
        "以下は今日のAI関連ニュースの見出しです。\n"
        "AI業界で就職・起業を目指す人向けに、重要なものを最大5つ選び、"
        "それぞれ「何が起きたか」を3行以内で要約してください。\n"
        "最後に「今日のひとこと」として、起業目線での気づきを1文添えてください。\n"
        "LINEで読みやすいよう、全体を1800文字以内にしてください。\n\n"
        + "\n".join(articles)
    )
    # 混雑(503)・タイムアウトに備え、モデルを変えながら最大6回まで試す
    # thinkingBudget=0 で思考を切ると応答が速くなり、タイムアウトしにくい
    last_error = None
    for model in ["gemini-3.5-flash", "gemini-3.5-flash-lite"]:
        for attempt in range(3):
            try:
                res = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key="
                    + GEMINI_API_KEY,
                    headers={"Content-Type": "application/json"},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "maxOutputTokens": 1500,
                            "thinkingConfig": {"thinkingBudget": 0},
                        },
                    },
                    timeout=120,
                )
            except requests.exceptions.RequestException as e:
                last_error = e
                time.sleep(15 * (attempt + 1))
                continue
            if res.status_code in (429, 503) and attempt < 2:
                last_error = res
                time.sleep(15 * (attempt + 1))
                continue
            res.raise_for_status()
            return res.json()["candidates"][0]["content"]["parts"][0]["text"]
    raise RuntimeError(f"Geminiが全モデルで応答しませんでした: {last_error}")


def send_to_line(text):
    """公式アカウントの友だち全員に一斉送信（1メッセージ5000文字まで）"""
    for i in range(0, len(text), 4900):
        res = requests.post(
            "https://api.line.me/v2/bot/message/broadcast",
            headers={
                "Authorization": f"Bearer {LINE_CHANNEL_ACCESS_TOKEN}",
                "Content-Type": "application/json",
            },
            json={
                "messages": [{"type": "text", "text": text[i : i + 4900]}],
            },
            timeout=30,
        )
        res.raise_for_status()


if __name__ == "__main__":
    articles = fetch_articles()
    if not articles:
        send_to_line("今日はAIニュースが見つかりませんでした。")
    else:
        send_to_line("📰 今日のAIニュース\n\n" + summarize(articles))
