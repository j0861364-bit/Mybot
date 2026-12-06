import os, requests, re, shutil, time, threading, http.server, socketserver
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

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    handler = http.server.SimpleHTTPRequestHandler
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("", port), handler)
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
    params = {
        "key": PIXABAY_KEY,
        "q": search_word,
        "per_page": 3,
        "orientation": "vertical",
        "safesearch": "true"
    }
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

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Namaste! 🙏\nMujhe koi bhi kahani / script bhej do.\nMain uski 2 video bana dunga:\n1. Hindi wali 🇮🇳\n2. English wali 🇺🇸")

async def handle_script(update: Update, context: ContextTypes.DEFAULT_TYPE):
    script = update.message.text
    if len(script) < 20:
        await update.message.reply_text("Thodi lambi script bhejo bhai, 2-3 line ki to ho.")
        return
    user_id = update.effective_user.id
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
            return

        search = get_search_word(english_script)
        clips = get_videos(search, folder)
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

def main():
    keep_alive()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_script))
    print("Bot Started...")
    app.run_polling()

if __name__ == "__main__":
    main()
