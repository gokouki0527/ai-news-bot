"""
AIニュース要約ボット（LINE版・完全無料）
Google ニュースからAI関連の記事を集め、Gemini（無料枠）で要約して
自分のLINEに送ります。
"""
import os
import urllib.parse

import feedparser
import requests

KEYWORDS = ["生成AI", "AIスタートアップ", "LLM"]
ARTICLES_PER_KEYWORD = 5

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
LINE_CHANNEL_ACCESS_TOKEN = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]
LINE_USER_ID = os.environ["LINE_USER_ID"]


def fetch_articles():
    articles, seen = [], set()
    for kw in KEYWORDS:
        q = urllib.parse.quote(f"{kw} when:1d")
        url = f"https://news.google.com/rss/search?q={q}&hl=ja&gl=JP&ceid=JP:ja"
        feed = feedparser.parse(url)
        for entry in feed.entries[:ARTICLES_PER_KEYWORD]:
            if entry.title not in seen:
                seen.add(entry.title)
                articles.append(f"- {entry.title}\n  {entry.link}")
    return articles


def summarize(articles):
    prompt = (
        "以下は今日のAI関連ニュースの見出しです。\n"
        "AI業界で就職・起業を目指す人向けに、重要なものを最大5つ選び、"
        "それぞれ「何が起きたか」を3行以内で要約してください。\n"
        "最後に「今日のひとこと」として、起業目線での気づきを1文添えてください。\n"
        "LINEで読みやすいよう、全体を1800文字以内にしてください。\n\n"
        + "\n".join(articles)
    )
    res = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
        headers={
            "x-goog-api-key": GEMINI_API_KEY,
            "Content-Type": "application/json",
        },
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=60,
    )
    res.raise_for_status()
    return res.json()["candidates"][0]["content"]["parts"][0]["text"]


def send_to_line(text):
    for i in range(0, len(text), 4900):
        res = requests.post(
            "https://api.line.me/v2/bot/message/push",
            headers={
                "Authorization": f"Bearer {LINE_CHANNEL_ACCESS_TOKEN}",
                "Content-Type": "application/json",
            },
            json={
                "to": LINE_USER_ID,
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
