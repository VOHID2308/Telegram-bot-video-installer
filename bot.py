import os
import re
import time
import json
import shutil
import uuid
import requests
from yt_dlp import YoutubeDL
import shutil as _sh

# ============== SOZLAMALAR ==============
TOKEN = "8436419962:AAHuL8NXqplswaO3KrVVrDcam5YxG0b8rvM
"
CHANNEL = "@Vohids_vlog"            # public kanal: "@username" ; private: -1001234567890
INVITE_LINK = None                   # private kanal bo'lsa: "https://t.me/+XXXX"
CONTACT_USERNAME = "Abduvohid_7767"  # @ belgisisz
CONTACT_USER_ID = None
FFMPEG_DIR = r"C:\ffmpeg\bin"        # ffmpeg joyi (zarur bo'lsa to'g'rilang)
# ========================================

BASE = f"https://api.telegram.org/bot{TOKEN}"
URL_RE = re.compile(r"https?://[^\s]+")
TELEGRAM_POST_RE = re.compile(r"https?://t\.me/.*", re.IGNORECASE)

# Foydalanuvchi obunasi tasdiqlangach RAM kesh
verified_users = set()

# Foydalanuvchi oxirgi yuborgan linkini saqlaymiz (tanlov callbackida ishlatamiz)
pending_url = {}  # user_id -> url

# Python jarayoniga ffmpeg yo'lini singdiramiz (PATH propagatsiyasi muammosiga qarshi)
if os.path.isdir(FFMPEG_DIR) and FFMPEG_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

# ------------- Telegram yordamchi funksiyalar -------------
def get_updates(offset=None, timeout=50):
    p = {"timeout": timeout}
    if offset is not None:
        p["offset"] = offset
    r = requests.get(f"{BASE}/getUpdates", params=p, timeout=70)
    r.raise_for_status()
    return r.json().get("result", [])

def send_message(chat_id, text, reply_to=None, reply_markup=None, disable_web_page_preview=True):
    d = {"chat_id": chat_id, "text": text, "disable_web_page_preview": disable_web_page_preview}
    if reply_to:
        d["reply_to_message_id"] = reply_to
    if reply_markup:
        d["reply_markup"] = json.dumps(reply_markup)
    requests.post(f"{BASE}/sendMessage", data=d, timeout=30)

def edit_message_text(chat_id, message_id, text, reply_markup=None, disable_web_page_preview=True):
    d = {"chat_id": chat_id, "message_id": message_id, "text": text, "disable_web_page_preview": disable_web_page_preview}
    if reply_markup:
        d["reply_markup"] = json.dumps(reply_markup)
    requests.post(f"{BASE}/editMessageText", data=d, timeout=30)

def answer_callback_query(callback_query_id, text=None, show_alert=False):
    d = {"callback_query_id": callback_query_id}
    if text:
        d["text"] = text
    if show_alert:
        d["show_alert"] = True
    requests.post(f"{BASE}/answerCallbackQuery", data=d, timeout=30)

def send_video(chat_id, filepath, caption=None, reply_to=None):
    with open(filepath, "rb") as f:
        files = {"video": f}
        d = {"chat_id": str(chat_id)}
        if caption:
            d["caption"] = caption
        if reply_to:
            d["reply_to_message_id"] = reply_to
        requests.post(f"{BASE}/sendVideo", data=d, files=files, timeout=600)

def send_document(chat_id, filepath, caption=None, reply_to=None):
    with open(filepath, "rb") as f:
        files = {"document": f}
        d = {"chat_id": str(chat_id)}
        if caption:
            d["caption"] = caption
        if reply_to:
            d["reply_to_message_id"] = reply_to
        requests.post(f"{BASE}/sendDocument", data=d, files=files, timeout=600)

def send_audio(chat_id, filepath, caption=None, reply_to=None):
    with open(filepath, "rb") as f:
        files = {"audio": f}
        d = {"chat_id": str(chat_id)}
        if caption:
            d["caption"] = caption
        if reply_to:
            d["reply_to_message_id"] = reply_to
        requests.post(f"{BASE}/sendAudio", data=d, files=files, timeout=600)

def get_chat_member(user_id):
    p = {"chat_id": CHANNEL, "user_id": user_id}
    r = requests.get(f"{BASE}/getChatMember", params=p, timeout=30)
    try:
        return r.json().get("result", {}).get("status")
    except Exception:
        return None

def is_subscribed(user_id):
    s = get_chat_member(user_id)
    return s in ("member", "administrator", "creator")

# ------------- Klaviaturalar -------------
def contact_url():
    if CONTACT_USERNAME:
        return f"https://t.me/{CONTACT_USERNAME}"
    if CONTACT_USER_ID:
        return f"tg://user?id={CONTACT_USER_ID}"
    return "https://t.me/"

def channel_url():
    if isinstance(CHANNEL, str) and CHANNEL.startswith("@"):
        return f"https://t.me/{CHANNEL[1:]}"
    return INVITE_LINK or "https://t.me/+YOUR_PRIVATE_INVITE_CODE"

def subscribe_keyboard():
    return {
        "inline_keyboard": [
            [{"text": "➕ Kanalga obuna bo‘lish", "url": channel_url()}],
            [{"text": "✅ Obuna bo‘ldim", "callback_data": "check_sub"}],
            [{"text": "📩 Menga yozish", "url": contact_url()}],
        ]
    }

def simple_contact_keyboard():
    return {"inline_keyboard": [[{"text": "📩 Menga yozish", "url": contact_url()}]]}

def choose_type_keyboard():
    return {
        "inline_keyboard": [
            [
                {"text": "🎬 Video",  "callback_data": "choose_video"},
                {"text": "🎵 Musiqa (video-dan)", "callback_data": "choose_audio"}
            ]
        ]
    }

# ------------- Yordamchi -------------
def looks_like_url(text):
    return URL_RE.search(text or "") is not None

def unsupported_telegram_post(url):
    return TELEGRAM_POST_RE.match(url or "") is not None

# ------------- Yuklash funksiyalari -------------
def ydl_common_opts(outtmpl):
    return {
        "outtmpl": outtmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": FFMPEG_DIR if os.path.isdir(FFMPEG_DIR) else _sh.which("ffmpeg") or None,
    }

def download_video_file(url, workdir):
    """
    Videoni MP4 ko'rinishida yuklab beradi (video+audio birlashtirib).
    """
    os.makedirs(workdir, exist_ok=True)
    outtmpl = os.path.join(workdir, "%(title).80s-%(id)s.%(ext)s")
    ydl_opts = ydl_common_opts(outtmpl)
    ydl_opts.update({
        "merge_output_format": "mp4",
        "format": "bv*+ba/b",
    })
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filepath = ydl.prepare_filename(info)
        if not os.path.exists(filepath):
            base, _ = os.path.splitext(filepath)
            cand = base + ".mp4"
            if os.path.exists(cand):
                filepath = cand
        return filepath

def download_audio_file(url, workdir):
    """
    Videodan audioni ajratib, MP3 (192 kbps) ko'rinishida beradi.
    """
    os.makedirs(workdir, exist_ok=True)
    outtmpl = os.path.join(workdir, "%(title).80s-%(id)s.%(ext)s")
    ydl_opts = ydl_common_opts(outtmpl)
    ydl_opts.update({
        "format": "bestaudio/best",
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
        # MP3 uchun chiqish nomini majburlash:
        "outtmpl": os.path.join(workdir, "%(title).80s-%(id)s.%(ext)s"),
    })
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        # postprocessor .mp3 ga aylantiradi
        base = ydl.prepare_filename(info)
        base_no_ext, _ = os.path.splitext(base)
        mp3_path = base_no_ext + ".mp3"
        if os.path.exists(mp3_path):
            return mp3_path
        # ba'zi hollarda nom boshqacha bo'lishi mumkin
        for fn in os.listdir(workdir):
            if fn.lower().endswith(".mp3"):
                return os.path.join(workdir, fn)
        return mp3_path  # bo'lmasa ham shu qaytadi (tekshiruvda xabar chiqadi)

# ------------- Handlerlar -------------
def handle_start(chat_id, message_id):
    intro = (
        "Salom! 👋\n"
        "Men video yuklab beruvchi botman.\n\n"
        "🛠 Nimalar qila olaman:\n"
        "• Instagram, TikTok, YouTube Shorts va o‘xshash platforma linklaridan videoni yuklab beraman.\n"
        "• Avval kanalimizga obuna bo‘lganingizni tekshiraman.\n\n"
        "📌 Qanday ishlatiladi:\n"
        "1) Pastdagi tugma orqali kanalga obuna bo‘ling.\n"
        "2) “✅ Obuna bo‘ldim” tugmasini bosing.\n"
        "3) Keyin video linkni yuboring — men yuklab, qaytaraman.\n\n"
        "“🎵 Musiqa (video-dan)” tanlasangiz, yuborgan video audiosi MP3 ko‘rinishida ajratib beriladi."
    )
    send_message(chat_id, intro, reply_to=message_id, reply_markup=subscribe_keyboard())

def handle_check_sub(callback_query):
    cq_id = callback_query["id"]
    from_user = callback_query["from"]
    user_id = from_user["id"]
    msg = callback_query.get("message")
    chat_id = msg["chat"]["id"]
    message_id = msg["message_id"]
    try:
        if is_subscribed(user_id):
            verified_users.add(user_id)
            answer_callback_query(cq_id, "Obuna tasdiqlandi ✅")
            edit_message_text(
                chat_id,
                message_id,
                "✅ Obuna tasdiqlandi!\n\nEndi video linkni yuboring, keyin “🎬 Video” yoki “🎵 Musiqa (video-dan)” tanlang.",
                reply_markup=simple_contact_keyboard()
            )
        else:
            answer_callback_query(cq_id, "Hali obuna bo‘lmaganga o‘xshaysiz. Avval obuna bo‘ling.", show_alert=True)
    except Exception:
        answer_callback_query(cq_id, "Tekshiruvda xatolik. Bot kanalga admin ekanini tekshiring.", show_alert=True)

def ask_type_selection(chat_id, reply_to, user_id, url):
    pending_url[user_id] = url  # foydalanuvchi uchun url ni saqlab qo'yamiz
    send_message(
        chat_id,
        "Qaysi turini yuklamoqchisiz?\n\n• 🎬 Video — video fayl\n• 🎵 Musiqa (video-dan) — videodagi audio MP3",
        reply_to,
        reply_markup=choose_type_keyboard()
    )

def process_download_video(chat_id, reply_to, url):
    tmpdir = os.path.join("downloads", str(uuid.uuid4()))
    try:
        send_message(chat_id, "⏳ Video yuklanmoqda, biroz kuting...", reply_to)
        filepath = download_video_file(url, tmpdir)
        size_mb = os.path.getsize(filepath) / (1024 * 1024)
        if size_mb > 48:
            send_document(chat_id, filepath, caption="✅ Video tayyor!", reply_to=reply_to)
        else:
            send_video(chat_id, filepath, caption="✅ Video tayyor!", reply_to=reply_to)
    except Exception as e:
        msg = str(e)
        if "ffmpeg is not installed" in msg.lower() or "ffmpeg not found" in msg.lower():
            send_message(chat_id, "⚠️ Ichki xatolik: ffmpeg topilmadi yoki yo‘li ko‘rsatilmagan. Admin bilan bog‘laning.", reply_to)
        else:
            send_message(chat_id, f"❌ Video yuklab bo‘lmadi yoki havola qo‘llab-quvvatlanmaydi.\n{e}", reply_to)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

def process_download_audio(chat_id, reply_to, url):
    tmpdir = os.path.join("downloads", str(uuid.uuid4()))
    try:
        send_message(chat_id, "⏳ Audio (MP3) tayyorlanmoqda, biroz kuting...", reply_to)
        filepath = download_audio_file(url, tmpdir)
        if not os.path.exists(filepath):
            raise RuntimeError("MP3 fayl topilmadi.")
        send_audio(chat_id, filepath, caption="✅ Audio tayyor (video-dan)!", reply_to=reply_to)
    except Exception as e:
        msg = str(e)
        if "ffmpeg is not installed" in msg.lower() or "ffmpeg not found" in msg.lower():
            send_message(chat_id, "⚠️ Ichki xatolik: ffmpeg topilmadi yoki yo‘li ko‘rsatilmagan. Admin bilan bog‘laning.", reply_to)
        else:
            send_message(chat_id, f"❌ Audio ajratib bo‘lmadi yoki havola qo‘llab-quvvatlanmaydi.\n{e}", reply_to)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

def handle_text_message(chat_id, user_id, text, reply_to):
    if not looks_like_url(text):
        if user_id in verified_users:
            send_message(chat_id, "📎 Video link yuboring (Instagram/TikTok/YouTube Shorts...).", reply_to)
        else:
            send_message(
                chat_id,
                "Video link yuborishdan oldin kanalga obuna bo‘ling va “✅ Obuna bo‘ldim” tugmasini bosing.",
                reply_to,
                reply_markup=subscribe_keyboard()
            )
        return

    url = URL_RE.search(text).group(0)

    if unsupported_telegram_post(url):
        send_message(
            chat_id,
            "⚠️ Telegram post havolasidan bot orqali to‘g‘ridan-to‘g‘ri video yuklab bo‘lmaydi.\n"
            "Iltimos, Instagram/TikTok/YouTube Shorts kabi platforma linkini yuboring.",
            reply_to
        )
        return

    if user_id in verified_users:
        ask_type_selection(chat_id, reply_to, user_id, url)
        return

    if is_subscribed(user_id):
        verified_users.add(user_id)
        send_message(chat_id, "✅ Obuna tasdiqlandi!", reply_to)
        ask_type_selection(chat_id, reply_to, user_id, url)
    else:
        send_message(
            chat_id,
            "❗ Avval kanalimizga obuna bo‘ling, so‘ng “✅ Obuna bo‘ldim” tugmasini bosing.",
            reply_to,
            reply_markup=subscribe_keyboard()
        )

def handle_choose_type(callback_query, kind):
    cq_id = callback_query["id"]
    from_user = callback_query["from"]
    user_id = from_user["id"]

    msg = callback_query.get("message")
    chat_id = msg["chat"]["id"]
    message_id = msg["message_id"]

    # URL saqlanganmi?
    url = pending_url.get(user_id)
    if not url:
        answer_callback_query(cq_id, "Link topilmadi. Iltimos, avval video link yuboring.", show_alert=True)
        return

    answer_callback_query(cq_id)  # jim tasdiq

    # Tanlov textini yangilab qo'yamiz (ixtiyoriy)
    try:
        if kind == "video":
            edit_message_text(chat_id, message_id, "🎬 Video tanlandi. Yuklab olish boshlanmoqda…")
            process_download_video(chat_id, message_id, url)
        else:
            edit_message_text(chat_id, message_id, "🎵 Audio (video-dan) tanlandi. Tayyorlanmoqda…")
            process_download_audio(chat_id, message_id, url)
    except Exception:
        # xatolik bo'lsa ham davom
        pass
    finally:
        # Bitta link faqat bitta yuklash jarayoni uchun saqlansin:
        pending_url.pop(user_id, None)

# ------------- Asosiy loop -------------
def main():
    offset = None
    while True:
        try:
            updates = get_updates(offset)
            for u in updates:
                offset = u["update_id"] + 1

                if "callback_query" in u:
                    cq = u["callback_query"]
                    data = cq.get("data")
                    if data == "check_sub":
                        handle_check_sub(cq)
                    elif data == "choose_video":
                        handle_choose_type(cq, "video")
                    elif data == "choose_audio":
                        handle_choose_type(cq, "audio")
                    else:
                        answer_callback_query(cq["id"])
                    continue

                msg = u.get("message") or u.get("edited_message")
                if not msg:
                    continue

                chat_id = msg["chat"]["id"]
                user_id = msg["from"]["id"]
                text = msg.get("text", "")

                if text.startswith("/start"):
                    handle_start(chat_id, msg.get("message_id"))
                    continue

                handle_text_message(chat_id, user_id, text, msg.get("message_id"))

        except Exception:
            time.sleep(2)

if __name__ == "__main__":
    # Diagnostika (ixtiyoriy)
    _path = _sh.which("ffmpeg")
    if not _path and os.path.isdir(FFMPEG_DIR):
        os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")
    main()
