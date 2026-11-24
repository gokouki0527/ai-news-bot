"""
AIニュース要約ボット（LINE・カード表示版／完全無料）
Google ニュースからAI関連の記事を集め、Gemini（無料枠）で要約して
LINEのカード（Flex Message）で友だち全員に一斉送信します。
カードは横にスワイプでき、各カードのボタンから元記事を開けます。
※ 無料枠は「人数 × 通数」で月200通まで。毎朝1通なら友だち6人まで無料枠内。
"""
import json
import os
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import feedparser
import requests

# 集めたいキーワード（自由に変えてOK）
KEYWORDS = ["生成AI", "AIスタートアップ", "LLM"]
ARTICLES_PER_KEYWORD = 5

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
LINE_CHANNEL_ACCESS_TOKEN = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]


def fetch_articles():
    """Google ニュースのRSSから記事（タイトル＋リンク）を集める"""
    articles, seen = [], set()
    for kw in KEYWORDS:
        q = urllib.parse.quote(f"{kw} when:1d")  # 直近1日分
        url = f"https://news.google.com/rss/search?q={q}&hl=ja&gl=JP&ceid=JP:ja"
        feed = feedparser.parse(url)
        for entry in feed.entries[:ARTICLES_PER_KEYWORD]:
            if entry.title not in seen:
                seen.add(entry.title)
                articles.append({"title": entry.title, "link": entry.link})
    return articles


def call_gemini(prompt):
    """Geminiを呼ぶ。混雑(503)・タイムアウト時はモデルを変えて最大6回試す"""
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
                            "maxOutputTokens": 2000,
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


def summarize_items(articles):
    """重要な記事を最大5つ選ばせ、カード用のJSONで返してもらう"""
    headlines = "\n".join(
        f"{i + 1}. {a['title']}" for i, a in enumerate(articles)
    )
    prompt = (
        "以下は今日のAI関連ニュースの見出し一覧です。\n"
        "AI業界で就職・起業を目指す人向けに、重要なものを最大5つ選んでください。\n"
        "出力はJSONだけにしてください。説明文やコードフェンスは付けないでください。\n"
        "形式: {\"hitokoto\": \"起業目線での気づきを1文\", \"items\": ["
        "{\"index\": 見出しの番号, "
        "\"headline\": \"見出しを20文字以内の短い日本語に言い換えたもの\", "
        "\"summary\": \"何が起きたかを60文字以内\", "
        "\"point\": \"なぜ大事かを30文字以内\"}]}\n\n"
        + headlines
    )
    raw = call_gemini(prompt)
    start, end = raw.find("{"), raw.rfind("}")
    data = json.loads(raw[start : end + 1])
    items = []
    for it in data.get("items", [])[:5]:
        idx = int(it.get("index", 0)) - 1
        if 0 <= idx < len(articles):
            items.append(
                {
                    "headline": str(it.get("headline", ""))[:40],
                    "summary": str(it.get("summary", ""))[:120],
                    "point": str(it.get("point", ""))[:60],
                    "link": articles[idx]["link"],
                }
            )
    return str(data.get("hitokoto", "")), items


def summarize_text(articles):
    """カード化に失敗したときの予備（今まで通りの文章版）"""
    prompt = (
        "以下は今日のAI関連ニュースの見出しです。\n"
        "AI業界で就職・起業を目指す人向けに、重要なものを最大5つ選び、"
        "それぞれ「何が起きたか」を3行以内で要約してください。\n"
        "最後に「今日のひとこと」として、起業目線での気づきを1文添えてください。\n"
        "LINEで読みやすいよう、全体を1800文字以内にしてください。\n\n"
        + "\n".join(f"- {a['title']}\n  {a['link']}" for a in articles)
    )
    return call_gemini(prompt)


def build_flex(hitokoto, items):
    """カード（Flex Message）の組み立て"""
    jst = timezone(timedelta(hours=9))
    today = datetime.now(jst).strftime("%m/%d")
    bubbles = [
        {
            "type": "bubble",
            "size": "kilo",
            "body": {
                "type": "box",
                "layout": "vertical",
                "spacing": "md",
                "contents": [
                    {
                        "type": "text",
                        "text": f"📰 今日のAIニュース {today}",
                        "weight": "bold",
                        "size": "xl",
                        "wrap": True,
                    },
                    {
                        "type": "text",
                        "text": "横にスワイプすると次のニュースが見られます →",
                        "size": "sm",
                        "color": "#888888",
                        "wrap": True,
                    },
                    {"type": "separator"},
                    {"type": "text", "text": "💡 今日のひとこと", "weight": "bold", "size": "md"},
                    {"type": "text", "text": hitokoto or "—", "size": "sm", "wrap": True},
                ],
            },
        }
    ]
    for i, it in enumerate(items, start=1):
        bubbles.append(
            {
                "type": "bubble",
                "size": "kilo",
                "body": {
                    "type": "box",
                    "layout": "vertical",
                    "spacing": "md",
                    "contents": [
                        {
                            "type": "text",
                            "text": f"ニュース {i}",
                            "size": "xs",
                            "color": "#1DB446",
                            "weight": "bold",
                        },
                        {
                            "type": "text",
                            "text": it["headline"],
                            "weight": "bold",
                            "size": "lg",
                            "wrap": True,
                        },
                        {"type": "text", "text": it["summary"], "size": "sm", "wrap": True},
                        {
                            "type": "text",
                            "text": f"👉 {it['point']}",
                            "size": "sm",
                            "color": "#555555",
                            "wrap": True,
                        },
                    ],
                },
                "footer": {
                    "type": "box",
                    "layout": "vertical",
                    "contents": [
                        {
                            "type": "button",
                            "style": "primary",
                            "color": "#1DB446",
                            "action": {
                                "type": "uri",
                                "label": "元記事を読む",
                                "uri": it["link"],
                            },
                        }
                    ],
                },
            }
        )
    return {"type": "carousel", "contents": bubbles}


def line_post(url, payload):
    res = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {LINE_CHANNEL_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )
    res.raise_for_status()


def send_flex(hitokoto, items):
    """カードを友だち全員に一斉送信"""
    line_post(
        "https://api.line.me/v2/bot/message/broadcast",
        {
            "messages": [
                {
                    "type": "flex",
                    "altText": "📰 今日のAIニュース",
                    "contents": build_flex(hitokoto, items),
                }
            ]
        },
    )


def send_to_line(text):
    """文章を友だち全員に一斉送信（予備用）"""
    for i in range(0, len(text), 4900):
        line_post(
            "https://api.line.me/v2/bot/message/broadcast",
            {"messages": [{"type": "text", "text": text[i : i + 4900]}]},
        )


if __name__ == "__main__":
    articles = fetch_articles()
    if not articles:
        send_to_line("今日はAIニュースが見つかりませんでした。")
    else:
        try:
            hitokoto, items = summarize_items(articles)
            if not items:
                raise ValueError("itemsが空でした")
            send_flex(hitokoto, items)
        except Exception:
            # カード化に失敗したら、今まで通りの文章版で送る
            send_to_line("📰 今日のAIニュース\n\n" + summarize_text(articles))
