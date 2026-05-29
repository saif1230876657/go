import os, re, json, tempfile, requests, yt_dlp, subprocess
import urllib.parse, asyncio, random, string, hashlib, time, math
import cv2, numpy as np, fitz
from pydub import AudioSegment
from gtts import gTTS
from rembg import remove as sa_remove_bg
from dotenv import load_dotenv
from youtube_transcript_api import YouTubeTranscriptApi
from reportlab.pdfgen import canvas as sa_pdf_canvas
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from google import genai
from google.genai import types as sa_genai_types
from groq import Groq
from deep_translator import GoogleTranslator

try:
    from pyzbar.pyzbar import decode as sa_decode_barcode
    SA_ZBAR_OK = True
except ImportError:
    SA_ZBAR_OK = False

from sa_config import (
    SA_BOT_NAME, SA_FB_URL, SA_DATA_FILE, SA_LOCKED_FEATURES,
    SA_LANGS, SA_LANG_PAGES, SA_EN, SA_AR
)

load_dotenv()

SA_GEMINI_CLIENT = genai.Client(api_key=os.getenv("GEMINI_KEY"))
SA_GROQ_CLIENT = Groq(api_key=os.getenv("GROQ_KEY"))

SA_HISTORY = {}
SA_USERS = {}
SA_PREMIUM = {}
SA_TODO = {}
SA_TRANS_CACHE = {}


def sa_save_data():
    try:
        data = {"users": {str(k): v for k, v in SA_USERS.items()},
                "premium": {str(k): v for k, v in SA_PREMIUM.items()},
                "todo": {str(k): v for k, v in SA_TODO.items()}}
        with open(SA_DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def sa_load_data():
    global SA_USERS, SA_PREMIUM, SA_TODO
    try:
        if os.path.exists(SA_DATA_FILE):
            with open(SA_DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            SA_USERS = {int(k): v for k, v in data.get("users", {}).items()}
            SA_PREMIUM = {int(k): v for k, v in data.get("premium", {}).items()}
            SA_TODO = {int(k): v for k, v in data.get("todo", {}).items()}
    except Exception:
        pass


def sa_init_user(uid, uname):
    if uid not in SA_USERS:
        SA_USERS[uid] = {"name": uname, "interactions": 0,
                         "last_imgs": [], "lang": "ar"}
    SA_USERS[uid]["interactions"] += 1
    return SA_USERS[uid]


def sa_is_premium(uid):
    return uid in SA_PREMIUM


def sa_unlock_premium(uid):
    SA_PREMIUM[uid] = int(time.time())
    sa_save_data()


async def sa_text(uid, key, **kw):
    lang = SA_USERS.get(uid, {}).get("lang", "ar")
    src = SA_EN.get(key, key)
    if lang == "en":
        text = src
    elif lang == "ar" and key in SA_AR:
        text = SA_AR[key]
    else:
        cache_key = f"{lang}_{hashlib.md5(src.encode('utf-8')).hexdigest()}"
        if cache_key in SA_TRANS_CACHE:
            text = SA_TRANS_CACHE[cache_key]
        else:
            try:
                tgt = lang if lang != "zh-CN" else "zh-CN"
                keys = []
                temp_src = src
                for m in re.finditer(r'\{(\w+)\}', src):
                    if m.group(1) not in keys:
                        keys.append(m.group(1))
                    temp_src = temp_src.replace(m.group(0), f"<{keys.index(m.group(1))}>")
                
                text = await asyncio.to_thread(
                    GoogleTranslator(source='en', target=tgt).translate, temp_src)
                
                for i, k in enumerate(keys):
                    text = text.replace(f"<{i}>", f"{{{k}}}")
                    text = text.replace(f"<{i}>".translate(str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')), f"{{{k}}}")
                
                SA_TRANS_CACHE[cache_key] = text
            except Exception:
                text = src
    if kw:
        try:
            text = text.format(**kw)
        except Exception:
            pass
    return text


async def sa_kb(uid, layout):
    kb = []
    for row in layout:
        r = []
        for key, cb_data in row:
            r.append(InlineKeyboardButton(
                await sa_text(uid, key), callback_data=cb_data))
        kb.append(r)
    return InlineKeyboardMarkup(kb)


def sa_hist_clear(uid):
    SA_HISTORY[str(uid)] = []

def sa_hist_get(uid):
    uid = str(uid)
    if uid not in SA_HISTORY:
        SA_HISTORY[uid] = []
    return SA_HISTORY[uid]

def sa_hist_add(uid, role, content):
    h = sa_hist_get(uid)
    h.append({"role": role, "content": content})
    if len(h) > 40:
        h[:] = h[-40:]


async def sa_chat(uid, uname, text, img_paths=None, pdf_ctx=None,
                  prompt_override=None, reply_ctx=None):
    u = sa_init_user(uid, uname)
    u_lang = u.get("lang", "ar")
    lang_name = SA_LANGS.get(u_lang, ("", "English"))[1]

    sys_p = prompt_override or f"أنت {SA_BOT_NAME} المساعد فائق الذكاء."
    sys_p += (f"\nCRITICAL: Answer ENTIRELY in {lang_name}."
              f" If Egyptian Arabic, be warm and native. Never say you are AI.")
    if reply_ctx:
        sys_p += f"\nUser replies to: {reply_ctx}"
    if pdf_ctx:
        sys_p += f"\nFile Context:\n{pdf_ctx[:15000]}"

    try:
        contents = []
        if not prompt_override:
            for msg in sa_hist_get(uid):
                r = "user" if msg["role"] == "user" else "model"
                contents.append(sa_genai_types.Content(
                    role=r, parts=[sa_genai_types.Part.from_text(
                        text=msg["content"])]))
        user_parts = [sa_genai_types.Part.from_text(text=text)]
        if img_paths:
            for p in img_paths:
                if os.path.exists(p):
                    with open(p, "rb") as fd:
                        user_parts.append(sa_genai_types.Part.from_bytes(
                            data=fd.read(), mime_type="image/jpeg"))
        contents.append(sa_genai_types.Content(
            role="user", parts=user_parts))
        res = SA_GEMINI_CLIENT.models.generate_content(
            model="gemini-2.5-flash", contents=contents,
            config=sa_genai_types.GenerateContentConfig(
                system_instruction=sys_p, temperature=0.7,
                tools=[{"google_search": {}}]))
        reply = res.text
    except Exception:
        try:
            msgs = [{"role": "system", "content": sys_p}]
            if not prompt_override:
                for msg in sa_hist_get(uid):
                    r = "user" if msg["role"] == "user" else "assistant"
                    msgs.append({"role": r, "content": msg["content"]})
            msgs.append({"role": "user", "content": text})
            res = SA_GROQ_CLIENT.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=msgs, temperature=0.7)
            reply = res.choices[0].message.content
        except Exception:
            import g4f
            reply = g4f.ChatCompletion.create(
                model=g4f.models.gpt_4o,
                messages=[{"role": "user", "content": text}])

    if not prompt_override:
        sa_hist_add(uid, "user", text)
        sa_hist_add(uid, "assistant", reply)
    return reply


def sa_extract_code(text):
    m = re.search(r'```(\w*)\n([\s\S]+?)```', text)
    return (m.group(1) or "python", m.group(2).strip()) if m else ("python", text.strip())

async def sa_run_code(uid, code, lang="python"):
    if lang.lower() not in ("python", "py", ""):
        return await sa_text(uid, "⚠️ Python only.")
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write(code)
            fname = f.name
        proc = subprocess.run(["python3", fname],
                              capture_output=True, text=True, timeout=15)
        os.unlink(fname)
        out = (proc.stdout or "")[:2500]
        err = (proc.stderr or "")[:1000]
        if err and not out:
            return await sa_text(uid, "❌ Error:\n```python\n{err}\n```", err=err)
        return await sa_text(uid, "✅ Output:\n```python\n{out}\n```", out=out or 'Success.')
    except Exception:
        return await sa_text(uid, "❌ Execution failed.")


async def sa_download(msg_obj, url, mode, uid):
    tmp = tempfile.mkdtemp()
    try:
        opts = {"outtmpl": os.path.join(tmp, "%(id)s.%(ext)s"),
                "quiet": True, "no_warnings": True,
                "nocheckcertificate": True, "socket_timeout": 30,
                "geo_bypass": True}
        if mode == "v_highest":
            opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
        elif mode == "v_high":
            opts["format"] = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best"
        elif mode == "v_low":
            opts["format"] = "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/worst"
        else:
            opts["format"] = "bestaudio/best"
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio",
                                       "preferredcodec": "mp3",
                                       "preferredquality": "320"}]
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
        files = os.listdir(tmp)
        if not files:
            raise Exception("No files downloaded")
        fpath = os.path.join(tmp, files[0])
        title = (info.get("title") or "Media")[:70]
        if mode in ("v_highest", "v_high", "v_low"):
            if fpath.endswith((".mp3", ".m4a")):
                await msg_obj.reply_audio(audio=open(fpath, "rb"), caption=title)
            else:
                await msg_obj.reply_video(video=open(fpath, "rb"),
                                          caption=title, supports_streaming=True)
        else:
            await msg_obj.reply_audio(audio=open(fpath, "rb"), caption=title)
    except Exception:
        await msg_obj.reply_text(await sa_text(uid, "err_msg"))
    finally:
        for f in os.listdir(tmp):
            try: os.remove(os.path.join(tmp, f))
            except Exception: pass
        try: os.rmdir(tmp)
        except Exception: pass


async def sa_osint_search(uid, query):
    platforms = {
        "GitHub": f"https://github.com/{query}",
        "Twitter/X": f"https://x.com/{query}",
        "Instagram": f"https://instagram.com/{query}",
        "TikTok": f"https://tiktok.com/@{query}",
        "Reddit": f"https://reddit.com/user/{query}",
        "YouTube": f"https://youtube.com/@{query}",
        "LinkedIn": f"https://linkedin.com/in/{query}",
        "Pinterest": f"https://pinterest.com/{query}",
        "Telegram": f"https://t.me/{query}",
        "Facebook": f"https://facebook.com/{query}",
    }
    report_title = await sa_text(uid, "OSINT Report for:")
    results = [f"🕵️ *{report_title}* `{query}`\n"]
    for name, url in platforms.items():
        try:
            r = await asyncio.to_thread(
                requests.head, url, timeout=5,
                allow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200:
                status = "✅ " + await sa_text(uid, "Found")
            else:
                status = "❌ " + await sa_text(uid, "Not Found")
        except Exception:
            status = "⚠️ " + await sa_text(uid, "Unknown")
        results.append(f"• *{name}*: {status}\n  {url}")
    return "\n".join(results)


async def sa_safe_calc(uid, expr):
    try:
        allowed = set("0123456789+-*/.() ")
        if not all(c in allowed for c in expr):
            return await sa_text(uid, "❌ Invalid expression")
        result = eval(expr, {"__builtins__": {}}, {"math": math})
        res_txt = await sa_text(uid, "Result:")
        return f"🧮 {res_txt} `{result}`"
    except Exception:
        return await sa_text(uid, "❌ Could not calculate.")


async def sa_convert_color(uid, hex_code):
    try:
        hex_code = hex_code.strip().lstrip("#")
        if len(hex_code) != 6:
            return await sa_text(uid, "❌ Invalid hex. Use format: #FF5733")
        r, g, b = int(hex_code[0:2], 16), int(hex_code[2:4], 16), int(hex_code[4:6], 16)
        r1, g1, b1 = r/255, g/255, b/255
        mx, mn = max(r1, g1, b1), min(r1, g1, b1)
        l = (mx + mn) / 2
        if mx == mn:
            h = s = 0
        else:
            d = mx - mn
            s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
            if mx == r1: h = (g1 - b1) / d + (6 if g1 < b1 else 0)
            elif mx == g1: h = (b1 - r1) / d + 2
            else: h = (r1 - g1) / d + 4
            h /= 6
        info_txt = await sa_text(uid, "Color Info:")
        return (f"🎨 *{info_txt}*\n"
                f"• HEX: `#{hex_code.upper()}`\n"
                f"• RGB: `({r}, {g}, {b})`\n"
                f"• HSL: `({int(h*360)}°, {int(s*100)}%, {int(l*100)}%)`")
    except Exception:
        return await sa_text(uid, "❌ Invalid color code.")


async def sa_format_json(uid, text):
    try:
        data = json.loads(text)
        return f"```json\n{json.dumps(data, indent=2, ensure_ascii=False)}\n```"
    except Exception:
        return await sa_text(uid, "❌ Invalid JSON.")
