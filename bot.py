import os, requests, re, shutil, time, threading, http.server, uuid, sys, subprocess
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from deep_translator import GoogleTranslator

try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except:
    FFMPEG = "ffmpeg"

# BUG FIX: Token me space / enter aaye to strip karo
TELEGRAM_TOKEN = (os.environ.get("TELEGRAM_TOKEN") or "").strip()
PIXABAY_KEY = (os.environ.get("PIXABAY_KEY") or "").strip()

STOPWORDS = {"what","if","you","your","when","how","why","the","a","an","is","are","was","were","this","that","ek","kya","hai","jo"}

user_photos = {}
user_voice_script = {}
busy_users = set()

# BUG FIX: Threading server, Render band nahi karega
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
    httpd = http.server.ThreadingHTTPServer(("", port), Handler)
    httpd.allow_reuse_address = True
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

# BUG FIX: Pixabay fail ho to crash nahi, khali list dega
def get_videos(search_word, folder):
    try:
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
            name = os.path.join(folder, f"clip_{search_word.replace(' ','_')}_{i}.mp4")
            open(name, "wb").write(requests.get(link, timeout=60).content)
            if os.path.getsize(name) > 10000:
                files.append(name)
        return files
    except Exception as e:
        print(f"Pixabay error {search_word}: {e}")
        return []

# BUG FIX: ffprobe nahi hai Render pe, isliye ffmpeg se duration
def get_audio_duration(audio_file):
    try:
        result = subprocess.run([FFMPEG, "-i", audio_file], capture_output=True, text=True)
        output = result.stderr + result.stdout
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", output)
        if m:
            h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            dur = h*3600 + mn*60 + s
            if dur > 5:
                return dur
    except Exception as e:
        print(f"Duration error: {e}")
    return 15.0

# BUG FIX: edge-tts 1 baar fail ho to 2nd baar try karo
def make_voice(txt_path, mp3_path, voice_name):
    for attempt in range(2):
        try:
            if os.path.exists(mp3_path):
                os.remove(mp3_path)
            os.system(f'edge-tts --file "{txt_path}" --write-media "{mp3_path}" --voice {voice_name}')
            if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 1000:
                return True
            time.sleep(2)
        except Exception as e:
            print(f"Voice error {voice_name} attempt {attempt}: {e}")
            time.sleep(2)
    return os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 1000

# BUG FIX: Script video me awaj kat-ti thi, ab clip repeat honge
def make_video(folder, clip_files, voice_file, out_name):
    voice_dur = get_audio_duration(voice_file) if voice_file else 30
    repeat_times = int(voice_dur / 25) + 1
    if repeat_times < 1:
        repeat_times = 1
    if repeat_times > 4:
        repeat_times = 4
    list_path = os.path.join(folder, f"list_{os.path.basename(out_name)}.txt")
    with open(list_path, "w") as f:
        for _ in range(repeat_times):
            for name in clip_files:
                f.write(f"file '{os.path.abspath(name)}'\n")
    temp = os.path.join(folder, f"temp_{os.path.basename(out_name)}")
    os.system(f'"{FFMPEG}" -f concat -safe 0 -i "{list_path}" -vf scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:-1:-1:color=black -c:v libx264 -preset veryfast -crf 28 -an "{temp}" -y')
    os.system(f'"{FFMPEG}" -i "{temp}" -i "{voice_file}" -shortest -c:v libx264 -preset veryfast -crf 28 -c:a aac "{out_name}" -y')
    return os.path.exists(out_name) and os.path.getsize(out_name) > 10000

# BUG FIX: Photo video me awaj kat-ti thi, ab photo awaj ke hisab se lambi hogi
def make_photo_video(folder, photo_paths, out_name, voice_file=None):
    clip_files = []
    total_duration = 15.0
    if voice_file and os.path.exists(voice_file):
        total_duration = get_audio_duration(voice_file)
        if total_duration < 5:
            total_duration = 15.0
    per_photo = total_duration / max(1, len(photo_paths))
    if per_photo < 3:
        per_photo = 3
    if per_photo > 20:
        per_photo = 20
    for i, photo in enumerate(photo_paths):
        if not os.path.exists(photo):
            continue
        clip = os.path.join(folder, f"photo_clip{i}.mp4")
        os.system(f'"{FFMPEG}" -loop 1 -i "{photo}" -t {per_photo} -vf scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:-1:-1:color=black,format=yuv420p -c:v libx264 -preset veryfast -crf 28 -r 24 "{clip}" -y')
        if os.path.exists(clip) and os.path.getsize(clip) > 1000:
            clip_files.append(clip)
    if not clip_files:
        return False
    list_path = os.path.join(folder, "photo_list.txt")
    with open(list_path, "w") as f:
        for name in clip_files:
            f.write(f"file '{os.path.abspath(name)}'\n")
    temp = os.path.join(folder, "photo_temp.mp4")
    os.system(f'"{FFMPEG}" -f concat -safe 0 -i "{list_path}" -c:v libx264 -preset veryfast -crf 28 -pix_fmt yuv420p "{temp}" -y')
    if voice_file and os.path.exists(voice_file):
        os.system(f'"{FFMPEG}" -i "{temp}" -i "{voice_file}" -shortest -c:v libx264 -preset veryfast -crf 28 -c:a aac "{out_name}" -y')
    else:
        shutil.copy(temp, out_name)
    return os.path.exists(out_name) and os.path.getsize(out_name) > 10000

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Namaste! 🙏\n\n1. Script bhejoge to Hindi + English video banegi\n\n2. Photo + Awaj wali video ke liye:\n   a) Pehle photo bhejo 📸\n   b) Fir wo script bhejo jo bolna hai 🗣️\n   c) Fir /banado likh do\nMain photo + awaj wali video bana dunga 🎬\n\nAtak jao to /clear likh ke naye se shuru karo.")

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id in busy_users:
        await update.message.reply_text("Ruk ja bhai, pehli video ban rahi hai 🙏")
        return
    file_id = None
    if update.message.photo:
        file_id = update.message.photo[-1].file_id
    elif update.message.document and update.message.document.mime_type and update.message.document.mime_type.startswith("image/"):
        file_id = update.message.document.file_id
    else:
        return
    try:
        file = await context.bot.get_file(file_id)
        folder = f"photos_{user_id}"
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{uuid.uuid4()}.jpg")
        await file.download_to_drive(path)
        if not os.path.exists(path) or os.path.getsize(path) < 1000:
            await update.message.reply_text("Photo download nahi hui, fir se bhejo.")
            return
        if user_id not in user_photos:
            user_photos[user_id] = []
        user_photos[user_id].append(path)
        await update.message.reply_text(f"Photo {len(user_photos[user_id])} mil gayi ✅\nAb agali photo bhejo, ya fir wo script bhejo jo awaj me bolna hai.")
    except Exception as e:
        await update.message.reply_text(f"Photo me error: {e}")

async def clear_photos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_photos[user_id] = []
    user_voice_script.pop(user_id, None)
    busy_users.discard(user_id)
    shutil.rmtree(f"photos_{user_id}", ignore_errors=True)
    await update.message.reply_text("Saaf kar diya 🧹 Ab naye se bhejo.")

async def reset_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    busy_users.discard(user_id)
    user_photos[user_id] = []
    user_voice_script.pop(user_id, None)
    shutil.rmtree(f"photos_{user_id}", ignore_errors=True)
    await update.message.reply_text("Ho gaya reset ✅ Ab naye se photo ya script bhejo.")

# BUG FIX: Photo snapshot + Hindi/English awaj auto-detect + voice retry
async def banado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id in busy_users:
        await update.message.reply_text("Pehli wali ban rahi hai bhai! Thoda ruk ja ⏳")
        return
    photos = user_photos.get(user_id, [])
    if not photos and os.path.exists(f"photos_{user_id}"):
        photos = [os.path.join(f"photos_{user_id}", f) for f in sorted(os.listdir(f"photos_{user_id}")) if os.path.isfile(os.path.join(f"photos_{user_id}", f))]
        user_photos[user_id] = photos
    # BUG FIX: Sirf sahi photo lo, kharab wali hata do
    photos = [p for p in photos if os.path.exists(p) and os.path.getsize(p) > 1000]
    if len(photos) < 2:
        await update.message.reply_text("Bhai kam se kam 2 photo to bhejo! 📸\nAgar photo bheji thi to /clear karke fir se bhejo.")
        return
    photos_snapshot = list(photos)
    user_photos[user_id] = []
    busy_users.add(user_id)
    script = user_voice_script.get(user_id, "")
    user_voice_script.pop(user_id, None)
    await update.message.reply_text(f"Mil gayi {len(photos_snapshot)} photo! {'Awaj ke saath' if script else 'Bina awaj ke'} video bana raha hu... 🎬")
    folder = f"photo_video_{user_id}_{int(time.time())}"
    os.makedirs(folder, exist_ok=True)
    out_name = os.path.join(folder, "photo_video.mp4")
    voice_file = None
    try:
        if script:
            txt_path = os.path.join(folder, "voice.txt")
            open(txt_path, "w", encoding="utf-8").write(script)
            voice_file = os.path.join(folder, "voice.mp3")
            is_hindi_voice = any('\u0900' <= c <= '\u097f' for c in script)
            voice_name = "hi-IN-MadhurNeural" if is_hindi_voice else "en-US-ChristopherNeural"
            ok_voice = make_voice(txt_path, voice_file, voice_name)
            if not ok_voice:
                voice_file = None
                await update.message.reply_text("Awaj nahi bani, bina awaj ki video bana raha hu.")
        ok = make_photo_video(folder, photos_snapshot, out_name, voice_file)
        if ok:
            with open(out_name, "rb") as vf:
                await update.message.reply_video(video=vf, caption="Ho gayi bhai! Photo + Awaj wali video 🎬")
        else:
            await update.message.reply_text("Photo video me error aaya, fir se try karo.")
    except Exception as e:
        await update.message.reply_text(f"Error: {e}")
    finally:
        busy_users.discard(user_id)
        for p in photos_snapshot:
            try:
                if os.path.exists(p):
                    os.remove(p)
            except:
                pass
        shutil.rmtree(folder, ignore_errors=True)

async def handle_script(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id in busy_users:
        await update.message.reply_text("Pehli wali video ban rahi hai bhai! Thoda ruk ja ⏳")
        return
    script = update.message.text.strip()
    if len(script) < 20:
        await update.message.reply_text("Thodi lambi script bhejo bhai, 2-3 line ki to ho.")
        return
    # BUG FIX: Photo padi hai to ye awaj wali script hai, normal video nahi
    if user_photos.get(user_id):
        user_voice_script[user_id] = script
        await update.message.reply_text(f"Awaj wali script mil gayi ✅\nAb /banado likh do, photo + isi awaj wali video bana dunga 🎬\nAgar normal video chahiye to pehle /clear likh ke fir script bhejo.")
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
        # BUG FIX: Voice 2 baar try karo
        ok_hindi_voice = make_voice(hindi_txt, hindi_mp3, "hi-IN-MadhurNeural")
        ok_english_voice = make_voice(english_txt, english_mp3, "en-US-ChristopherNeural")
        if not ok_hindi_voice or not ok_english_voice:
            await update.message.reply_text("Voice banne me error aaya, fir se script bhejo.")
            shutil.rmtree(folder, ignore_errors=True)
            return
        search = get_search_word(english_script)
        clips = get_videos(search, folder)
        # BUG FIX: Video na mile to 3 baar try karo, alag-alag naam se
        if not clips:
            clips = get_videos("cinematic story", folder)
        if not clips:
            clips = get_videos("nature", folder)
        if not clips:
            await update.message.reply_text("Video nahi mili, dusri script bhejo.")
            shutil.rmtree(folder, ignore_errors=True)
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
        print("ERROR: TELEGRAM_TOKEN env me nahi hai!")
        sys.exit(1)
    keep_alive()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("banado", banado))
    app.add_handler(CommandHandler("clear", clear_photos))
    app.add_handler(CommandHandler("reset", reset_bot))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_script))
    print("Bot Started...")
    app.run_polling()

if __name__ == "__main__":
    main()
