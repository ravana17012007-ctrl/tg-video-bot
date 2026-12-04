import os
import glob
import threading
from flask import Flask
import telebot
from telebot import types
import yt_dlp

BOT_TOKEN = os.environ.get("BOT_TOKEN", "9190673398:AAErO0jIhI1hMRkifcxdCNLfKN5UMjqzieo")
bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

DOWNLOAD_DIR = "/tmp/downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
pending_yt = {}


@app.route("/")
def health():
    return "Bot is alive!"


def cleanup(prefix):
    for f in glob.glob(os.path.join(DOWNLOAD_DIR, f"{prefix}*")):
        try:
            os.remove(f)
        except OSError:
            pass


def download_media(url, opts):
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = ydl.prepare_filename(info)
        base, _ = os.path.splitext(path)
        for ext in (".mp4", ".mkv", ".webm", ".mp3", ".m4a"):
            if os.path.exists(base + ext):
                return base + ext
        return path


@bot.message_handler(commands=["start"])
def start(msg):
    bot.reply_to(msg, "Send an Instagram link (auto original quality) or YouTube link (choose quality).")


@bot.message_handler(func=lambda m: bool(m.text))
def handle_link(msg):
    url = msg.text.strip()
    chat_id = msg.chat.id

    # Instagram -> Auto download original/best quality
    if "instagram.com" in url:
        status = bot.reply_to(msg, "Downloading Instagram video in original quality...")
        prefix = f"ig_{msg.message_id}_"
        opts = {
            "outtmpl": os.path.join(DOWNLOAD_DIR, f"{prefix}%(title).30s.%(ext)s"),
            "format": "best",
            "quiet": True,
        }
        try:
            file_path = download_media(url, opts)
            with open(file_path, "rb") as vid:
                bot.send_video(chat_id, vid, reply_to_message_id=msg.message_id)
            bot.delete_message(chat_id, status.message_id)
        except Exception as e:
            bot.edit_message_text(f"Instagram failed: {e}", chat_id, status.message_id)
        finally:
            cleanup(prefix)
        return

    # YouTube -> Show quality buttons
    if "youtube.com" in url or "youtu.be" in url:
        pending_yt[chat_id] = url
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(
            types.InlineKeyboardButton("360p", callback_data="yt_360"),
            types.InlineKeyboardButton("720p", callback_data="yt_720"),
            types.InlineKeyboardButton("1080p", callback_data="yt_1080"),
            types.InlineKeyboardButton("Audio (MP3)", callback_data="yt_mp3"),
        )
        bot.reply_to(msg, "Choose YouTube quality:", reply_markup=markup)
        return

    bot.reply_to(msg, "Send a valid Instagram or YouTube link.")


@bot.callback_query_handler(func=lambda c: c.data.startswith("yt_"))
def handle_yt_quality(call):
    chat_id = call.message.chat.id
    url = pending_yt.get(chat_id)
    if not url:
        bot.answer_callback_query(call.id, "Expired. Send the link again.")
        return

    choice = call.data.replace("yt_", "")
    bot.answer_callback_query(call.id, f"Selected {choice}")
    bot.edit_message_text(f"Downloading YouTube ({choice})...", chat_id, call.message.message_id)

    prefix = f"yt_{call.message.message_id}_"
    outtmpl = os.path.join(DOWNLOAD_DIR, f"{prefix}%(title).30s.%(ext)s")

    yt_extractor = {
        "youtube": {
            "player_client": ["tv_embedded", "android", "web"]
        }
    }

    if choice == "mp3":
        opts = {
            "outtmpl": outtmpl,
            "format": "bestaudio/best",
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3"}],
            "extractor_args": yt_extractor,
            "quiet": True,
        }
    else:
        opts = {
            "outtmpl": outtmpl,
            "format": f"best[height<={choice}][ext=mp4]/best[height<={choice}]/best",
            "extractor_args": yt_extractor,
            "quiet": True,
        }

    try:
        file_path = download_media(url, opts)
        with open(file_path, "rb") as media:
            if choice == "mp3":
                bot.send_audio(chat_id, media)
            else:
                bot.send_video(chat_id, media)
        bot.delete_message(chat_id, call.message.message_id)
    except Exception as e:
        bot.edit_message_text(f"YouTube failed: {e}", chat_id, call.message.message_id)
    finally:
        cleanup(prefix)


def run_bot():
    bot.remove_webhook()
    bot.infinity_polling(skip_pending=True)


if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port)
