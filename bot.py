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
       
