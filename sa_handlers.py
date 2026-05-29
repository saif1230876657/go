import os, re, tempfile, asyncio, requests, hashlib, random, string
import urllib.parse, json
import cv2
from pydub import AudioSegment
from gtts import gTTS
import subprocess
from youtube_transcript_api import YouTubeTranscriptApi
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, constants
from telegram.ext import ContextTypes

from sa_config import (SA_LANGS, SA_LANG_PAGES, SA_FB_URL,
                        SA_LOCKED_FEATURES, SA_EN)
from sa_core import (
    SA_USERS, SA_PREMIUM, SA_TODO, SA_GROQ_CLIENT,
    sa_init_user, sa_is_premium, sa_unlock_premium,
    sa_text, sa_kb, sa_hist_clear, sa_hist_get,
    sa_chat, sa_extract_code, sa_run_code, sa_download,
    sa_osint_search, sa_save_data, sa_safe_calc,
    sa_convert_color, sa_format_json, SA_ZBAR_OK,
    sa_remove_bg
)

try:
    from sa_core import sa_decode_barcode
except ImportError:
    sa_decode_barcode = None


async def sa_main_menu(msg, uid, edit=False):
    layout = [
        [("cat_ai", "cat_ai"), ("cat_tools", "cat_tools")],
        [("cat_media", "cat_media"), ("cat_edu", "cat_edu")],
        [("cat_life", "cat_life"), ("cat_docs", "cat_docs")],
        [("cat_premium", "cat_premium"), ("cat_lang", "cat_lang")],
    ]
    kb = await sa_kb(uid, layout)
    text = await sa_text(uid, "menu_main")
    if edit:
        await msg.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    else:
        await msg.reply_text(text, reply_markup=kb, parse_mode="Markdown")


async def sa_show_premium_prompt(q, uid):
    text = await sa_text(uid, "premium_locked")
    follow_txt = await sa_text(uid, "premium_follow")
    verify_txt = await sa_text(uid, "premium_verify")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(follow_txt, url=SA_FB_URL)],
        [InlineKeyboardButton(verify_txt, callback_data="fb_verify")],
    ])
    await q.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")


def sa_build_lang_page(page_idx):
    if page_idx >= len(SA_LANG_PAGES):
        page_idx = 0
    codes = SA_LANG_PAGES[page_idx]
    kb = []
    for i in range(0, len(codes), 2):
        row = []
        for code in codes[i:i+2]:
            flag, name = SA_LANGS[code]
            row.append(InlineKeyboardButton(
                f"{flag} {name}", callback_data=f"lang_{code}"))
        kb.append(row)
    nav = []
    if page_idx > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"langp_{page_idx-1}"))
    nav.append(InlineKeyboardButton(
        f"{page_idx+1}/{len(SA_LANG_PAGES)}", callback_data="noop"))
    if page_idx < len(SA_LANG_PAGES) - 1:
        nav.append(InlineKeyboardButton("▶️", callback_data=f"langp_{page_idx+1}"))
    kb.append(nav)
    return InlineKeyboardMarkup(kb)


async def sa_cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid, uname = update.effective_user.id, update.effective_user.first_name
    sa_hist_clear(uid)
    sa_init_user(uid, uname)
    kb = sa_build_lang_page(0)
    msg = await sa_text(uid, "start_msg", name=uname)
    await update.message.reply_text(msg, reply_markup=kb, parse_mode="Markdown")


async def sa_cmd_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    sa_hist_clear(uid)
    await update.message.reply_text(await sa_text(uid, "reset_msg"))


async def sa_cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        await sa_text(update.effective_user.id, "help_msg"),
        parse_mode="Markdown")


async def sa_cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid, uname = update.effective_user.id, update.effective_user.first_name
    u = sa_init_user(uid, uname)
    lang_name = SA_LANGS.get(u["lang"], ("", u["lang"]))[1]
    await update.message.reply_text(
        await sa_text(uid, "stats_msg", inter=u["interactions"], lang=lang_name),
        parse_mode="Markdown")


async def sa_cmd_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await sa_main_menu(update.message, update.effective_user.id)


async def sa_handle_msg(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if not text:
        return
    uid, uname = update.effective_user.id, update.effective_user.first_name

    replied = update.message.reply_to_message
    reply_ctx, img_path = None, None
    if replied:
        reply_ctx = replied.text or replied.caption
        if replied.photo:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as f:
                file = await replied.photo[-1].get_file()
                await file.download_to_drive(f.name)
                img_path = f.name

    action = ctx.user_data.get("action")
    if action:
        await ctx.bot.send_chat_action(
            chat_id=update.effective_chat.id,
            action=constants.ChatAction.TYPING)
        try:
            if action == "menu_img":
                trans = await sa_chat(uid, uname,
                    f"Translate to English for image prompt: {text}",
                    prompt_override="You are a translator. Output ONLY English.")
                await update.message.reply_photo(photo=(
                    f"https://image.pollinations.ai/prompt/"
                    f"{urllib.parse.quote(trans)}?nologo=true&width=1024&height=1024"))
            elif action == "menu_qr":
                await update.message.reply_photo(photo=(
                    f"https://quickchart.io/qr?text="
                    f"{urllib.parse.quote(text)}&margin=2&size=500"))
            elif action == "menu_wa_qr":
                p = text.split(" ", 1)
                url = f"https://wa.me/{p[0]}?text={urllib.parse.quote(p[1] if len(p)>1 else '')}"
                await update.message.reply_photo(photo=(
                    f"https://quickchart.io/qr?text="
                    f"{urllib.parse.quote(url)}&margin=2&size=500"))
            elif action == "menu_tts":
                tts_lang = SA_USERS.get(uid, {}).get("lang", "ar")
                if "-" in tts_lang:
                    tts_lang = tts_lang.split("-")[0]
                try:
                    tts = gTTS(text=text, lang=tts_lang)
                except Exception:
                    tts = gTTS(text=text, lang="en")
                with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as f:
                    tts.save(f.name)
                    await update.message.reply_voice(voice=open(f.name, "rb"))
                    os.remove(f.name)
            elif action == "menu_ip":
                r = await asyncio.to_thread(requests.get,
                    f"http://ip-api.com/json/{text.strip()}", timeout=10)
                d = r.json()
                tpl = await sa_text(uid, "IP Info:\n• IP: {ip}\n• Country: {country}\n• City: {city}\n• ISP: {isp}\n• Org: {org}")
                result = "🌐 *" + tpl.format(ip=d.get('query','N/A'), country=d.get('country','N/A'), city=d.get('city','N/A'), isp=d.get('isp','N/A'), org=d.get('org','N/A')) + "*"
                await update.message.reply_text(result, parse_mode="Markdown")
            elif action == "menu_short":
                r = await asyncio.to_thread(requests.get,
                    f"http://tinyurl.com/api-create.php?url={text.strip()}", timeout=10)
                await update.message.reply_text(f"🔗 {r.text}")
            elif action == "menu_osint":
                res = await sa_osint_search(uid, text.strip())
                await update.message.reply_text(res, parse_mode="Markdown")
            elif action == "menu_weather":
                r = await asyncio.to_thread(requests.get,
                    f"https://wttr.in/{text.strip()}?format=j1", timeout=10)
                d = r.json()
                cur = d.get("current_condition", [{}])[0]
                desc = cur.get("weatherDesc",[{}])[0].get("value","")
                desc_tr = await sa_text(uid, desc) if desc else ""
                tpl = await sa_text(uid, "Weather — {city}\n• Temp: {temp}°C\n• Feels: {feels}°C\n• Humidity: {humidity}%\n• Wind: {wind} km/h\n• {desc}")
                result = "🌤️ *" + tpl.format(city=text.strip(), temp=cur.get('temp_C','?'), feels=cur.get('FeelsLikeC','?'), humidity=cur.get('humidity','?'), wind=cur.get('windspeedKmph','?'), desc=desc_tr) + "*"
                await update.message.reply_text(result, parse_mode="Markdown")
            elif action == "menu_crypto":
                sym = text.strip().upper()
                if not sym.endswith("USDT"):
                    sym += "USDT"
                r = await asyncio.to_thread(requests.get,
                    f"https://api.binance.com/api/v3/ticker/price?symbol={sym}",
                    timeout=10)
                await update.message.reply_text(
                    f"💹 {sym}: `{r.json().get('price','N/A')}`",
                    parse_mode="Markdown")
            elif action == "menu_whois":
                dom = urllib.parse.urlparse(text.strip()).netloc or text.strip()
                r = await asyncio.to_thread(requests.get,
                    f"https://networkcalc.com/api/dns/whois/{dom}", timeout=10)
                info = str(r.json().get("whois", "No data"))[:3000]
                whois_txt = await sa_text(uid, "WHOIS Data:")
                await update.message.reply_text(f"🔎 *{whois_txt}*\n```\n{info}\n```",
                                                parse_mode="Markdown")
            elif action == "menu_hash":
                md5 = hashlib.md5(text.encode()).hexdigest()
                sha = hashlib.sha256(text.encode()).hexdigest()
                hash_txt = await sa_text(uid, "Hash Results:")
                await update.message.reply_text(
                    f"🔒 *{hash_txt}*\n• MD5: `{md5}`\n• SHA-256: `{sha}`",
                    parse_mode="Markdown")
            elif action == "menu_yt_thumb":
                vid = re.search(r'(?:v=|/)([0-9A-Za-z_-]{11}).*', text)
                if vid:
                    await update.message.reply_photo(
                        f"http://img.youtube.com/vi/{vid.group(1)}/maxresdefault.jpg")
                else:
                    await update.message.reply_text(await sa_text(uid, "err_msg"))
            elif action == "chat_image":
                reply = await sa_chat(uid, uname, text,
                    img_paths=SA_USERS.get(uid, {}).get("last_imgs", []))
                await update.message.reply_text(reply, parse_mode="Markdown")
            elif action == "chat_pdf":
                reply = await sa_chat(uid, uname, text,
                    pdf_ctx=ctx.user_data.get("pdf_context"))
                await update.message.reply_text(reply, parse_mode="Markdown")
            elif action == "menu_calc":
                await update.message.reply_text(
                    await sa_safe_calc(uid, text), parse_mode="Markdown")
            elif action == "menu_color":
                await update.message.reply_text(
                    await sa_convert_color(uid, text), parse_mode="Markdown")
            elif action == "menu_json_fmt":
                await update.message.reply_text(
                    await sa_format_json(uid, text), parse_mode="Markdown")
            elif action == "menu_unit":
                reply = await sa_chat(uid, uname,
                    f"Convert this unit precisely and show the math: {text}",
                    prompt_override="You are a precise unit converter. Show the conversion with formula.")
                await update.message.reply_text(reply, parse_mode="Markdown")
            elif action == "todo_add":
                if uid not in SA_TODO:
                    SA_TODO[uid] = []
                SA_TODO[uid].append(text)
                sa_save_data()
                await update.message.reply_text(
                    await sa_text(uid, "todo_added"))
            else:
                prompt = f"Perform this task: {action.replace('menu_', '')} on: {text}"
                reply = await sa_chat(uid, uname, prompt)
                await update.message.reply_text(reply, parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(await sa_text(uid, "err_msg"))
        ctx.user_data["action"] = None
        if img_path:
            try: os.remove(img_path)
            except Exception: pass
        return

    urls = re.findall(r'(https?://[^\s]+)', text)
    if urls and not replied:
        ctx.user_data["dl_url"] = urls[0]
        layout = [
            [("dl_highest", "dl_v_highest")],
            [("dl_high", "dl_v_high"), ("dl_low", "dl_v_low")],
            [("dl_audio", "dl_v_audio")],
        ]
        if "youtu" in urls[0]:
            layout.append([("yt_sum", "yt_summary")])
        kb = await sa_kb(uid, layout)
        return await update.message.reply_text(
            await sa_text(uid, "msg_link_detected"), reply_markup=kb)

    if "```" in text:
        l, code = sa_extract_code(text)
        ctx.user_data["pending_code"] = (l, code)
        kb = await sa_kb(uid, [[("run_code", "run_code")]])
        return await update.message.reply_text(
            await sa_text(uid, "msg_code_detected"), reply_markup=kb)

    await ctx.bot.send_chat_action(
        chat_id=update.effective_chat.id,
        action=constants.ChatAction.TYPING)
    reply = await sa_chat(uid, uname, text,
                          img_paths=[img_path] if img_path else None, reply_ctx=reply_ctx)
    await update.message.reply_text(reply, parse_mode="Markdown")
    if img_path:
        try: os.remove(img_path)
        except Exception: pass


async def sa_process_vision_request(ctx, update, uid, uname, files, caption):
    if caption:
        await ctx.bot.send_chat_action(
            chat_id=update.effective_chat.id,
            action=constants.ChatAction.TYPING)
        reply = await sa_chat(uid, uname, caption, img_paths=files)
        await update.message.reply_text(reply, parse_mode="Markdown")
        for f in files:
            try: os.remove(f)
            except Exception: pass
        return

    u = sa_init_user(uid, uname)
    first_ext = files[0].split('.')[-1].lower()
    if first_ext == "pdf":
        try:
            import fitz
            doc = fitz.open(files[0])
            ctx.user_data["pdf_context"] = "".join([page.get_text() for page in doc])
            kb = await sa_kb(uid, [
                [("pdf_chat", "pdf_chat"), ("pdf_solve", "pdf_solve")],
                [("pdf_summary", "pdf_summary"), ("pdf_trans", "pdf_trans")],
            ])
            await update.message.reply_text(await sa_text(uid, "file_pdf_saved"), reply_markup=kb)
        except Exception:
            await update.message.reply_text(await sa_text(uid, "err_msg"))
        for f in files:
            try: os.remove(f)
            except Exception: pass
        return

    u["last_imgs"] = files
    kb = await sa_kb(uid, [
        [("img_analyze", "img_analyze"), ("img_solve", "img_solve")],
        [("img_chat", "img_chat"), ("img_ocr", "img_ocr")],
        [("img_rmbg", "img_rmbg"), ("img_bw", "img_filter_bw")],
        [("img_barcode", "img_barcode"), ("img_meme", "img_meme")],
    ])
    await update.message.reply_text(
        await sa_text(uid, "file_img_saved"), reply_markup=kb)


async def sa_handle_vision(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid, uname = update.effective_user.id, update.effective_user.first_name
    
    if update.message.photo:
        file, ext = await update.message.photo[-1].get_file(), "jpg"
    else:
        file = await update.message.document.get_file()
        ext = update.message.document.file_name.split('.')[-1].lower()

    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}") as f:
        await file.download_to_drive(f.name)
        fname = f.name

    caption = update.message.caption or ""
    media_group_id = update.message.media_group_id

    if media_group_id:
        if "media_groups" not in ctx.bot_data:
            ctx.bot_data["media_groups"] = {}
        if media_group_id not in ctx.bot_data["media_groups"]:
            ctx.bot_data["media_groups"][media_group_id] = {"files": [], "caption": ""}
            async def process_group():
                await asyncio.sleep(2)
                group = ctx.bot_data["media_groups"].pop(media_group_id, None)
                if group:
                    await sa_process_vision_request(ctx, update, uid, uname, group["files"], group["caption"])
            asyncio.create_task(process_group())
            
        ctx.bot_data["media_groups"][media_group_id]["files"].append(fname)
        if caption:
            ctx.bot_data["media_groups"][media_group_id]["caption"] = caption
        return
    else:
        await sa_process_vision_request(ctx, update, uid, uname, [fname], caption)


async def sa_handle_media(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid, uname = update.effective_user.id, update.effective_user.first_name
    await ctx.bot.send_chat_action(
        chat_id=update.effective_chat.id,
        action=constants.ChatAction.TYPING)

    if update.message.video:
        file, ext = await update.message.video.get_file(), "mp4"
    elif update.message.audio:
        file, ext = await update.message.audio.get_file(), "mp3"
    elif update.message.voice:
        file, ext = await update.message.voice.get_file(), "ogg"
    else:
        return

    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}") as f:
        await file.download_to_drive(f.name)
        fname = f.name

    if ext == "mp4":
        ctx.user_data["last_vid"] = fname
        kb = await sa_kb(uid, [
            [("vid_aud", "vid_audio"), ("vid_trans", "vid_trans")],
            [("vid_gif", "vid_gif")],
        ])
        return await update.message.reply_text(
            await sa_text(uid, "file_vid_saved"), reply_markup=kb)

    try:
        with open(fname, "rb") as f_read:
            res = SA_GROQ_CLIENT.audio.transcriptions.create(
                file=("audio.mp3", f_read.read()),
                model="whisper-large-v3",
                response_format="text")
        if res:
            reply = await sa_chat(uid, uname,
                f"Respond to this transcribed text: {res}")
            await update.message.reply_text(f"🎤: _{res}_\n\n{reply}", parse_mode="Markdown")
        else:
            await update.message.reply_text(await sa_text(uid, "err_msg"))
    except Exception:
        await update.message.reply_text(await sa_text(uid, "err_msg"))
    finally:
        try: os.remove(fname)
        except Exception: pass
