import os, requests, re, shutil, time, threading, http.server, socketserver, uuid, sys
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from deep_translator import GoogleTranslator

try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except:
    FFMPEG = "ffmpeg"

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
PIXABAY_KEY = os.environ.get("PIXABAY_KEY")

STOPWORDS = {"what","if","you","your","when","how","why","the","a","an","is","are","was","were","this","that","ek","kya","hai","jo"}

user_photos = {}
busy_users = set()

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Bot is Alive")
        def log_message(self, format, *args):
            return
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

def get_search_word(text):
    words = re.findall(r"[a-zA-Z]+", text.lower())
    keywords = [w for w in words if w not in STOPWORDS and len(w) > 3]
    if len(keywords) >= 2:
        return " ".join(keywords[:2])
    if keywords:
        return keywords[0]
    return "cinematic story"

def safe_translate(text, src, dest):
    try:
        if len(text) < 4000:
            return GoogleTranslator(source=src, target=dest).translate(text)
        parts = [text[i:i+4000] for i in range(0, len(text), 4000)]
        out = ""
        for p in parts:
            out += GoogleTranslator(source=src, target=dest).translate(p) + " "
        return out
    except:
        return text

def get_videos(search_word, folder):
    params = {"key": PIXABAY_KEY, "q": search_word, "per_page": 3, "orientation": "vertical", "safesearch": "true"}
    r = requests.get("https://pixabay.com/api/videos/", params=params, timeout=30)
    videos = r.json().get('hits', [])
    files = []
    for i, v in enumerate(videos):
        vid = v.get('videos', {})
        link = None
        for quality in ['medium', 'large', 'small', 'tiny']:
            if quality in vid:
                link = vid[quality]['url']
                break
        if not link:
            continue
        name = os.path.join(folder, f"clip{i}.mp4")
        open(name, "wb").write(requests.get(link, timeout=60).content)
        files.append(name)
    return files

def make_video(folder, clip_files, voice_file, out_name):
    list_path = os.path.join(folder, "list.txt")
    with open(list_path, "w") as f:
        for name in clip_files:
            f.write(f"file '{os.path.abspath(name)}'\n")
    temp = os.path.join(folder, "temp.mp4")
    os.system(f'"{FFMPEG}" -f concat -safe 0 -i "{list_path}" -vf scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:-1:-1:color=black -c:v libx264 -preset veryfast -crf 28 -an "{temp}" -y')
    os.system(f'"{FFMPEG}" -i "{temp}" -i "{voice_file}" -shortest -c:v libx264 -preset veryfast -crf 28 -c:a aac "{out_name}" -y')
    return os.path.exists(out_name)

def make_photo_video(folder, photo_paths, out_name):
    clip_files = []
    for i, photo in enumerate(photo_paths):
        if not os.path.exists(photo):
            continue
        clip = os.path.join(folder, f"photo_clip{i}.mp4")
        os.system(f'"{FFMPEG}" -loop 1 -i "{photo}" -t 2 -vf scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:-1:-1:color=black,format=yuv420p -c:v libx264 -preset veryfast -crf 28 -r 24 "{clip}" -y')
        if os.path.exists(clip):
            clip_files.append(clip)
    if not clip_files:
        return False
    list_path = os.path.join(folder, "photo_list.txt")
    with open(list_path, "w") as f:
        for name in clip_files:
            f.write(f"file '{os.path.abspath(name)}'\n")
    os.system(f'"{FFMPEG}" -f concat -safe 0 -i "{list_path}" -c:v libx264 -preset veryfast -crf 28 -pix_fmt yuv420p "{out_name}" -y')
    return os.path.exists(out_name)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Namaste! 🙏\nMujhe koi bhi kahani / script bhej do.\nMain uski 2 video bana dunga:\n1. Hindi wali 🇮🇳\n2. English wali 🇺🇸\n\nOR\n\nPhoto se video banani hai to:\n1. Mujhe jitni chahe photo bhejo 📸\n2. Fir /banado likh do\nGalat photo aa jaye to /clear likh do\nMain photo jod ke video bana dunga 🎬")

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id in busy_users:
        await update.message.reply_text("Ruk ja bhai, pehli video ban rahi hai, uske baad photo bhej 🙏")
        return
    file_id = None
    if update.message.photo:
        file_id = update.message.photo[-1].file_id
    elif update.message.document and update.message.document.mime_type and update.message.document.mime_type.startswith("image/"):
        file_id = update.message.document.file_id
    else:
        return
    file = await context.bot.get_file(file_id)
    folder = f"photos_{user_id}"
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{uuid.uuid4()}.jpg")
    await file.download_to_drive(path)
    if user_id not in user_photos:
        user_photos[user_id] = []
    user_photos[user_id].append(path)
    await update.message.reply_text(f"Photo {len(user_photos[user_id])} mil gayi ✅\nAb agali photo bhejo ya /banado likh do.")

async def clear_photos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id in busy_users:
        await update.message.reply_text("Video ban rahi hai bhai, thoda ruk ja, uske baad clear karna.")
        return
    user_photos[user_id] = []
    shutil.rmtree(f"photos_{user_id}", ignore_errors=True)
    await update.message.reply_text("Saari photo saaf kar di 🧹 Ab nayi photo bhejo.")

async def banado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id in busy_users:
        await update.message.reply_text("Arre pehli wali video ban rahi hai bhai! Thoda ruk ja ⏳")
        return
    photos = user_photos.get(user_id, [])
    if not photos and os.path.exists(f"photos_{user_id}"):
        photos = [os.path.join(f"photos_{user_id}", f) for f in sorted(os.listdir(f"photos_{user_id}"))]
        user_photos[user_id] = photos
    if len(photos) < 2:
        await update.message.reply_text("Bhai kam se kam 2 photo to bhejo! 📸")
        return
    busy_users.add(user_id)
    await update.message.reply_text(f"Mil gayi {len(photos)} photo! Video bana raha hu... 30 sec lagega 🎬")
    folder = f"photo_video_{user_id}_{int(time.time())}"
    os.makedirs(folder, exist_ok=True)
    out_name = os.path.join(folder, "photo_video.mp4")
    try:
        ok = make_photo_video(folder, photos, out_name)
        if ok:
            with open(out_name, "rb") as vf:
                await update.message.reply_video(video=vf, caption="Ho gayi bhai! Photo wali video 🎬")
        else:
            await update.message.reply_text("Photo video me error aaya, fir se try karo.")
    except Exception as e:
        await update.message.reply_text(f"Error: {e}")
    finally:
        busy_users.discard(user_id)
    shutil.rmtree(f"photos_{user_id}", ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)
    user_photos[user_id] = []

async def handle_script(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id in busy_users:
        await update.message.reply_text("Pehli wali video ban rahi hai bhai! Thoda ruk ja ⏳")
        return
    script = update.message.text
    if len(script) < 20:
        await update.message.reply_text("Thodi lambi script bhejo bhai, 2-3 line ki to ho.")
        return
    busy_users.add(user_id)
    msg_id = update.message.message_id
    folder = f"u{user_id}_{msg_id}_{int(time.time())}"
    os.makedirs(folder, exist_ok=True)
    await update.message.reply_text("Mil gayi script! ✅\nDono video bana raha hu... 1-2 min lagega.")
    try:
        is_hindi = any('\u0900' <= c <= '\u097f' for c in script)
        if is_hindi:
            hindi_script = script
            english_script = safe_translate(script, 'hi', 'en')
        else:
            english_script = script
            hindi_script = safe_translate(script, 'en', 'hi')
        hindi_txt = os.path.join(folder, "hindi.txt")
        english_txt = os.path.join(folder, "english.txt")
        open(hindi_txt, "w", encoding="utf-8").write(hindi_script)
        open(english_txt, "w", encoding="utf-8").write(english_script)
        hindi_mp3 = os.path.join(folder, "hindi.mp3")
        english_mp3 = os.path.join(folder, "english.mp3")
        os.system(f'edge-tts --file "{hindi_txt}" --write-media "{hindi_mp3}" --voice hi-IN-MadhurNeural')
        os.system(f'edge-tts --file "{english_txt}" --write-media "{english_mp3}" --voice en-US-ChristopherNeural')
        if not os.path.exists(hindi_mp3) or not os.path.exists(english_mp3):
            await update.message.reply_text("Voice banne me error aaya, fir se script bhejo.")
            shutil.rmtree(folder, ignore_errors=True)
            busy_users.discard(user_id)
            return
        search = get_search_word(english_script)
        clips = get_videos(search, folder)
        if not clips:
            await update.message.reply_text("Video nahi mili, dusri script bhejo.")
            shutil.rmtree(folder, ignore_errors=True)
            busy_users.discard(user_id)
            return
        hindi_video = os.path.join(folder, "hindi_video.mp4")
        if make_video(folder, clips, hindi_mp3, hindi_video):
            await update.message.reply_text("Hindi wali video ready hai 🇮🇳")
            with open(hindi_video, "rb") as vf:
                await update.message.reply_video(video=vf, caption="Hindi Version")
        else:
            await update.message.reply_text("Hindi video me error aaya.")
        english_video = os.path.join(folder, "english_video.mp4")
        if make_video(folder, clips, english_mp3, english_video):
            await update.message.reply_text("English wali video ready hai 🇺🇸")
            with open(english_video, "rb") as vf:
                await update.message.reply_video(video=vf, caption="English Version")
        else:
            await update.message.reply_text("English video me error aaya.")
        await update.message.reply_text("Ho gaya! Dono mil gayi.")
        shutil.rmtree(folder, ignore_errors=True)
    except Exception as e:
        await update.message.reply_text(f"Error: {e}")
        shutil.rmtree(folder, ignore_errors=True)
    finally:
        busy_users.discard(user_id)

def main():
    if not TELEGRAM_TOKEN:
        print("ERROR: TELEGRAM_TOKEN env me nahi hai! Render me ja ke Environment me daalo.")
        sys.exit(1)
    keep_alive()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("banado", banado))
    app.add_handler(CommandHandler("clear", clear_photos))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_script))
    print("Bot Started...")
    app.run_polling()

if __name__ == "__main__":
    main()
