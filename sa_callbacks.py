import os, re, tempfile, asyncio, requests, random, string, json
import cv2
from pydub import AudioSegment
import subprocess
from youtube_transcript_api import YouTubeTranscriptApi
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, constants
from telegram.ext import ContextTypes

from sa_config import (SA_LANGS, SA_LANG_PAGES, SA_FB_URL,
                        SA_LOCKED_FEATURES)
from sa_core import (
    SA_USERS, SA_PREMIUM, SA_TODO, SA_GROQ_CLIENT,
    sa_init_user, sa_is_premium, sa_unlock_premium,
    sa_text, sa_kb, sa_chat, sa_run_code, sa_download,
    sa_save_data, SA_ZBAR_OK, sa_remove_bg
)

try:
    from sa_core import sa_decode_barcode
except ImportError:
    sa_decode_barcode = None

from sa_handlers import sa_main_menu, sa_show_premium_prompt, sa_build_lang_page


async def sa_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid, uname = q.from_user.id, q.from_user.first_name
    await q.answer()
    d = q.data

    if d.startswith("lang_"):
        code = d[5:]
        if uid not in SA_USERS:
            sa_init_user(uid, uname)
        SA_USERS[uid]["lang"] = code
        sa_save_data()
        name = SA_LANGS.get(code, ("", code))[1]
        await q.edit_message_text(f"✅ {name}")
        await sa_main_menu(q.message, uid)
        return

    if d.startswith("langp_"):
        page = int(d[6:])
        kb = sa_build_lang_page(page)
        await q.edit_message_reply_markup(reply_markup=kb)
        return

    if d == "noop":
        return

    if d == "menu_back":
        return await sa_main_menu(q.message, uid, edit=True)

    if d == "cat_lang":
        kb = sa_build_lang_page(0)
        await q.edit_message_text("🌐", reply_markup=kb)
        return

    if d == "cat_ai":
        kb = await sa_kb(uid, [
            [("btn_trans", "menu_trans"), ("btn_grammar", "menu_grammar")],
            [("btn_ai_scan", "menu_ai"), ("btn_email", "menu_email")],
            [("btn_summary", "menu_summary"), ("btn_code", "menu_codeexp")],
            [("btn_sql", "menu_sql"), ("btn_seo", "menu_seo")],
            [("btn_paraphrase", "menu_paraphrase"), ("btn_eli5", "menu_eli5")],
            [("back", "menu_back")],
        ])
        return await q.edit_message_text(
            await sa_text(uid, "cat_ai"), reply_markup=kb)

    if d == "cat_tools":
        kb = await sa_kb(uid, [
            [("btn_ip", "menu_ip"), ("btn_osint", "menu_osint")],
            [("btn_mail", "menu_mail"), ("btn_whois", "menu_whois")],
            [("btn_pass", "menu_pass"), ("btn_fake", "menu_fakedata")],
            [("btn_hash", "menu_hash"), ("btn_short", "menu_short")],
            [("btn_time", "menu_time"), ("btn_unit", "menu_unit")],
            [("btn_calc", "menu_calc"), ("btn_color", "menu_color")],
            [("btn_json_fmt", "menu_json_fmt")],
            [("back", "menu_back")],
        ])
        return await q.edit_message_text(
            await sa_text(uid, "cat_tools"), reply_markup=kb)

    if d == "cat_media":
        kb = await sa_kb(uid, [
            [("btn_img", "menu_img")],
            [("btn_qr", "menu_qr"), ("btn_wa_qr", "menu_wa_qr")],
            [("btn_tts", "menu_tts"), ("btn_yt_thumb", "menu_yt_thumb")],
            [("back", "menu_back")],
        ])
        return await q.edit_message_text(
            await sa_text(uid, "cat_media"), reply_markup=kb)

    if d == "cat_edu":
        kb = await sa_kb(uid, [
            [("btn_flashcard", "menu_flashcard"), ("btn_quiz", "menu_quiz")],
            [("btn_lang_practice", "menu_lang_practice"), ("btn_explain", "menu_explain")],
            [("back", "menu_back")],
        ])
        return await q.edit_message_text(
            await sa_text(uid, "cat_edu"), reply_markup=kb)

    if d == "cat_life":
        kb = await sa_kb(uid, [
            [("btn_weather", "menu_weather"), ("btn_crypto", "menu_crypto")],
            [("btn_diet", "menu_diet"), ("btn_recipe", "menu_recipe")],
            [("btn_movie", "menu_movie"), ("btn_interview", "menu_interview")],
            [("btn_story", "menu_story"), ("btn_travel", "menu_travel")],
            [("btn_medical", "menu_medical"), ("btn_horoscope", "menu_horoscope")],
            [("btn_motivation", "menu_motivation"), ("btn_trivia", "menu_trivia")],
            [("btn_name_meaning", "menu_name_meaning")],
            [("back", "menu_back")],
        ])
        return await q.edit_message_text(
            await sa_text(uid, "cat_life"), reply_markup=kb)

    if d == "cat_docs":
        kb = await sa_kb(uid, [
            [("btn_txt_pdf", "menu_txt_pdf"), ("btn_web_pdf", "menu_web_pdf")],
            [("btn_todo", "menu_todo"), ("btn_meeting", "menu_meeting")],
            [("back", "menu_back")],
        ])
        return await q.edit_message_text(
            await sa_text(uid, "cat_docs"), reply_markup=kb)

    if d == "cat_premium":
        if sa_is_premium(uid):
            kb = await sa_kb(uid, [
                [("btn_resume", "menu_resume"), ("btn_debate", "menu_debate")],
                [("btn_poem", "menu_poem")],
                [("back", "menu_back")],
            ])
            return await q.edit_message_text(
                await sa_text(uid, "cat_premium") + " ✅", reply_markup=kb)
        else:
            return await sa_show_premium_prompt(q, uid)

    if d == "fb_verify":
        await q.edit_message_text(await sa_text(uid, "premium_wait"))
        await asyncio.sleep(5)
        sa_unlock_premium(uid)
        await q.message.edit_text(await sa_text(uid, "premium_done"))
        await sa_main_menu(q.message, uid)
        return

    if d.startswith("menu_"):
        if d in SA_LOCKED_FEATURES and not sa_is_premium(uid):
            return await sa_show_premium_prompt(q, uid)

        if d == "menu_mail":
            try:
                login = ''.join(random.choices(string.ascii_lowercase + string.digits, k=10))
                domain = "1secmail.com"
                try:
                    dr = await asyncio.to_thread(requests.get,
                        "https://www.1secmail.com/api/v1/?action=getDomainList", timeout=5)
                    domains = dr.json()
                    if domains:
                        domain = domains[0]
                except Exception:
                    pass
                email = f"{login}@{domain}"
                ctx.user_data["temp_mail"] = [login, domain]
                check_txt = await sa_text(uid, "check_mail")
                new_txt = await sa_text(uid, "new_mail")
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(check_txt, callback_data="check_mail")],
                    [InlineKeyboardButton(new_txt, callback_data="menu_mail")],
                ])
                await q.edit_message_text(f"📬 `{email}`",
                    parse_mode="Markdown", reply_markup=kb)
                return
            except Exception:
                await q.edit_message_text(await sa_text(uid, "err_msg"))
                return

        if d == "menu_pass":
            pw = ''.join(random.choices(
                string.ascii_letters + string.digits + '!@#$%^&*', k=20))
            await q.edit_message_text(f"🔑 `{pw}`", parse_mode="Markdown")
            return

        if d == "menu_todo":
            tasks = SA_TODO.get(uid, [])
            if tasks:
                task_list = "\n".join([f"  {i+1}. {t}" for i, t in enumerate(tasks)])
                title = await sa_text(uid, "Todo List:")
                text = f"✅ *{title}*\n{task_list}"
            else:
                text = await sa_text(uid, "todo_empty")
            add_txt = await sa_text(uid, "todo_add_btn")
            clear_txt = await sa_text(uid, "todo_clear_btn")
            back_txt = await sa_text(uid, "back")
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(add_txt, callback_data="todo_add")],
                [InlineKeyboardButton(clear_txt, callback_data="todo_clear")],
                [InlineKeyboardButton(back_txt, callback_data="menu_back")],
            ])
            await q.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")
            return

        if d == "menu_motivation":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Give me one powerful motivational quote with the author name."
                " Make it inspiring and beautiful.")
            await q.message.reply_text(reply, parse_mode="Markdown")
            return

        if d == "menu_trivia":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Give me one fun trivia question with 4 choices (A/B/C/D)"
                " and reveal the answer at the end.")
            await q.message.reply_text(reply, parse_mode="Markdown")
            return

        ctx.user_data["action"] = d
        await q.edit_message_text(await sa_text(uid, "prompt_data"))
        return

    if d == "todo_add":
        ctx.user_data["action"] = "todo_add"
        await q.edit_message_text(await sa_text(uid, "prompt_data"))
        return

    if d == "todo_clear":
        SA_TODO[uid] = []
        sa_save_data()
        await q.edit_message_text(await sa_text(uid, "todo_cleared"))
        return

    if d.startswith("vid_"):
        vid = ctx.user_data.get("last_vid")
        if not vid or not os.path.exists(vid):
            return await q.edit_message_text(await sa_text(uid, "err_msg"))
        await q.message.delete()
        await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
        if d == "vid_audio":
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as o:
                AudioSegment.from_file(vid).export(o.name, format="mp3")
                await q.message.reply_audio(audio=open(o.name, "rb"))
                os.remove(o.name)
        elif d == "vid_trans":
            with open(vid, "rb") as fr:
                res = SA_GROQ_CLIENT.audio.transcriptions.create(
                    file=("audio.mp3", fr.read()),
                    model="whisper-large-v3", response_format="text")
            if res:
                reply = await sa_chat(uid, uname, f"Summarize: {res}")
                await q.message.reply_text(reply, parse_mode="Markdown")
        elif d == "vid_gif":
            with tempfile.NamedTemporaryFile(delete=False, suffix=".gif") as o:
                subprocess.run(["ffmpeg", "-i", vid, "-vf",
                    "fps=10,scale=320:-1:flags=lanczos", "-y", o.name],
                    capture_output=True)
                await q.message.reply_animation(animation=open(o.name, "rb"))
                os.remove(o.name)

    elif d.startswith("img_"):
        imgs = SA_USERS.get(uid, {}).get("last_imgs", [])
        if not imgs or not any(os.path.exists(i) for i in imgs):
            return await q.edit_message_text(await sa_text(uid, "err_msg"))

        if d == "img_chat":
            ctx.user_data["action"] = "chat_image"
            await q.edit_message_text(await sa_text(uid, "prompt_data"))

        elif d == "img_analyze":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Analyze this image in comprehensive detail. Describe everything"
                " you see: objects, people, text, colors, setting, mood, and any"
                " educational content. If there are questions or homework,"
                " explain them step by step. If there is text, read it all."
                " Be thorough and helpful.", img_paths=imgs)
            await q.message.reply_text(reply, parse_mode="Markdown")

        elif d == "img_solve":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Solve all questions in the image. Provide ONLY the final direct answers (e.g., 1: X, 2: Y) without any long explanations or steps.",
                img_paths=imgs)
            await q.message.reply_text(reply, parse_mode="Markdown")

        elif d == "img_ocr":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Extract ALL readable text exactly as written. If no text, say 'No text found'.", img_paths=imgs)
            await q.message.reply_text(f"📝\n\n{reply}", parse_mode="Markdown")

        elif d == "img_meme":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Generate 3 hilarious meme captions for this image.", img_paths=imgs)
            await q.message.reply_text(reply, parse_mode="Markdown")

        elif d == "img_filter_bw":
            await q.message.delete()
            for img in imgs:
                gray = cv2.cvtColor(cv2.imread(img), cv2.COLOR_BGR2GRAY)
                cv2.imwrite(img, gray)
                await q.message.reply_photo(photo=open(img, "rb"))

        elif d == "img_rmbg":
            await q.message.delete()
            for img in imgs:
                with open(img, "rb") as i:
                    out = await asyncio.to_thread(sa_remove_bg, i.read())
                with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as o:
                    o.write(out)
                    await q.message.reply_document(document=open(o.name, "rb"))
                    os.remove(o.name)

        elif d == "img_barcode":
            if SA_ZBAR_OK and sa_decode_barcode:
                results = []
                for img in imgs:
                    barcodes = sa_decode_barcode(cv2.imread(img))
                    if barcodes:
                        results.extend([b.data.decode('utf-8') for b in barcodes])
                if results:
                    result = "\n".join(results)
                    bc_txt = await sa_text(uid, "Barcode:")
                    await q.edit_message_text(f"📷 *{bc_txt}*\n`{result}`", parse_mode="Markdown")
                else:
                    await q.edit_message_text(await sa_text(uid, "📷 No barcode detected."))
            else:
                await q.edit_message_text(await sa_text(uid, "⚠️ Barcode reader unavailable."))

    elif d.startswith("pdf_"):
        pdf = ctx.user_data.get("pdf_context")
        if not pdf:
            return await q.edit_message_text(await sa_text(uid, "err_msg"))
        if d == "pdf_chat":
            ctx.user_data["action"] = "chat_pdf"
            await q.edit_message_text(await sa_text(uid, "prompt_data"))
        elif d == "pdf_solve":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Solve all questions in this PDF. Provide direct answers only.", pdf_ctx=pdf)
            await q.message.reply_text(reply, parse_mode="Markdown")
        elif d == "pdf_summary":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Summarize this PDF comprehensively.", pdf_ctx=pdf)
            await q.message.reply_text(reply, parse_mode="Markdown")
        elif d == "pdf_trans":
            await q.message.delete()
            await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
            reply = await sa_chat(uid, uname,
                "Translate this PDF content accurately.", pdf_ctx=pdf)
            await q.message.reply_text(reply, parse_mode="Markdown")

    elif d.startswith("dl_"):
        url = ctx.user_data.get("dl_url")
        if not url:
            return await q.edit_message_text(await sa_text(uid, "err_msg"))
        mode = d.replace("dl_", "")
        await q.edit_message_text(await sa_text(uid, "dl_msg"))
        await sa_download(q.message, url, mode, uid)

    elif d == "yt_summary":
        url = ctx.user_data.get("dl_url")
        await q.message.delete()
        await ctx.bot.send_chat_action(chat_id=q.message.chat_id, action=constants.ChatAction.TYPING)
        try:
            vid = re.search(r'(?:v=|/)([0-9A-Za-z_-]{11}).*', url).group(1)
            try:
                ts = YouTubeTranscriptApi.get_transcript(vid, languages=['ar', 'en'])
            except Exception:
                ts = YouTubeTranscriptApi.get_transcript(vid)
            txt = ' '.join([t['text'] for t in ts])[:15000]
            reply = await sa_chat(uid, uname, f"Summarize this video: {txt}")
            await q.message.reply_text(reply, parse_mode="Markdown")
        except Exception:
            await q.message.reply_text(await sa_text(uid, "err_msg"))

    elif d == "run_code":
        await q.edit_message_reply_markup(reply_markup=None)
        p = ctx.user_data.get("pending_code")
        if p:
            await ctx.bot.send_chat_action(
                chat_id=q.message.chat_id,
                action=constants.ChatAction.TYPING)
            res = await sa_run_code(uid, p[1], p[0])
            await q.message.reply_text(res, parse_mode="Markdown")

    elif d == "check_mail":
        mail = ctx.user_data.get("temp_mail")
        if mail:
            try:
                r = await asyncio.to_thread(requests.get,
                    f"https://www.1secmail.com/api/v1/?action=getMessages"
                    f"&login={mail[0]}&domain={mail[1]}", timeout=10)
                msgs = r.json()
                if msgs:
                    output = []
                    for m in msgs[:5]:
                        mr = await asyncio.to_thread(requests.get,
                            f"https://www.1secmail.com/api/v1/?action=readMessage"
                            f"&login={mail[0]}&domain={mail[1]}&id={m['id']}",
                            timeout=10)
                        body = mr.json().get('textBody', '')[:500]
                        frm_txt = await sa_text(uid, "From:")
                        sub_txt = await sa_text(uid, "Subject:")
                        output.append(f"📩 *{frm_txt}* {m['from']}\n"
                                     f"*{sub_txt}* {m['subject']}\n{body}")
                    await q.message.reply_text("\n\n---\n\n".join(output),
                        parse_mode="Markdown")
                else:
                    await q.answer(await sa_text(uid, "📭 Inbox empty"), show_alert=True)
            except Exception:
                await q.answer(await sa_text(uid, "❌ Error checking mail"), show_alert=True)
