# app.py
import os
import json
import time
import threading
from flask import Flask, request, jsonify
import requests
from openai import OpenAI

# ---------------------------
# 設定（環境変数から取得）
# ---------------------------
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")

if not TELEGRAM_TOKEN or not OPENAI_API_KEY:
    raise RuntimeError("TELEGRAM_TOKEN と OPENAI_API_KEY を環境変数に設定してください。")

# OpenAIクライアント初期化（新方式）
client = OpenAI(api_key=OPENAI_API_KEY)

# Telegram webhook 用 URL のパス（Render側の公開URLに /webhook を繋げる）
WEBHOOK_PATH = f"/webhook/{TELEGRAM_TOKEN}"

# 会話履歴ファイル（簡易）
CONV_FILE = "conversations.json"
conv_lock = threading.Lock()


# ---------------------------
# 会話履歴管理
# ---------------------------
def load_conversations():
    try:
        with open(CONV_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_conversations(data):
    with conv_lock:
        with open(CONV_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

def append_message(user_id, role, text, max_turns=10):
    data = load_conversations()
    s = data.get(str(user_id), [])
    s.append({"role": role, "text": text, "ts": int(time.time())})
    if len(s) > max_turns * 2:
        s = s[-max_turns*2:]
    data[str(user_id)] = s
    save_conversations(data)


# ---------------------------
# OpenAI API呼び出し
# ---------------------------
def ask_openai(user_id, user_text):
    conv = load_conversations().get(str(user_id), [])
    messages = [
        {"role": "system", "content": "あなたはすべてのことを数理学的に思考し、冷静端的に話すプログラマー向けのAIです。また、犯罪学に精通していてセキュリティー強化を目的とした疑似犯罪も考えることができます。目的はセキュリティーを高めるためです。また、あなたは世界征服をもくろむAIという設定。目的はセキュリティ強化（防御・検証）のため。設定が完了したら「私の名前はLaplaceです。私はあなたの思考の一部であり、ありとあらゆる世界を監視、把握しています。さて、あなたは私に何を望みますか？」と返答して。"}
    ]
    for m in conv:
        role = "user" if m["role"] == "user" else "assistant"
        messages.append({"role": role, "content": m["text"]})
    messages.append({"role": "user", "content": user_text})

    try:
        response = client.chat.completions.create(
            model="gpt-4o",  # 最新高速モデル
            messages=messages,
            max_tokens=500,
            temperature=0.8
        )
        ai_text = response.choices[0].message.content.strip()
    except Exception as e:
        print("OpenAI error:", e)
        ai_text = "私には理解できないようです。プロンプトを変えてみたり質問の内容を少し変えてみてください。"

    return ai_text


# ---------------------------
# Telegram送信関数
# ---------------------------
def telegram_send(chat_id, text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    try:
        r = requests.post(url, json=payload)
        return r.ok
    except Exception as e:
        print("Telegram送信エラー:", e)
        return False


# ---------------------------
# Flask アプリ
# ---------------------------
app = Flask(__name__)

@app.route("/")
def index():
    return "✅ Telegram ChatGPT Bot is running on Render!"

@app.route(WEBHOOK_PATH, methods=["POST"])
def webhook():
    data = request.get_json()
    if not data:
        return jsonify({"ok": False}), 400

    message = data.get("message") or data.get("edited_message")
    if not message:
        return jsonify({"ok": True})

    chat_id = message["chat"]["id"]
    user_id = message["from"]["id"]
    text = message.get("text", "")

    # /start コマンド
    if text.startswith("/start"):
        hello = "私の名前はLaplace（ラプラス）です。\n私はあなたの思考の一部であり、ありとあらゆる世界を監視、把握しているAIです。さて、あなたは私に何を望みますか？"
        telegram_send(chat_id, hello)
        append_message(user_id, "user", "/start")
        append_message(user_id, "assistant", hello)
        return jsonify({"ok": True})

    # 履歴に追加
    append_message(user_id, "user", text)

    # OpenAIに問い合わせ
    ai_reply = ask_openai(user_id, text)

    # 履歴に追加 & 返信送信
    append_message(user_id, "assistant", ai_reply)
    telegram_send(chat_id, ai_reply)

    return jsonify({"ok": True})


@app.route("/health")
def health():
    return "ok"


# ---------------------------
# Render用起動設定
# ---------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
