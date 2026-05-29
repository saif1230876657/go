import os
from dotenv import load_dotenv
from telegram.ext import (Application, CommandHandler,
                           MessageHandler, CallbackQueryHandler, filters)

from sa_core import sa_load_data
from sa_handlers import (sa_cmd_start, sa_cmd_reset, sa_cmd_help,
                          sa_cmd_stats, sa_cmd_menu,
                          sa_handle_msg, sa_handle_vision,
                          sa_handle_media)
from sa_callbacks import sa_callback

load_dotenv()


def sa_main():
    sa_load_data()

    app = Application.builder().token(
        os.getenv("BOT_TOKEN")).build()

    app.add_handler(CommandHandler("start", sa_cmd_start))
    app.add_handler(CommandHandler("reset", sa_cmd_reset))
    app.add_handler(CommandHandler("help", sa_cmd_help))
    app.add_handler(CommandHandler("stats", sa_cmd_stats))
    app.add_handler(CommandHandler("menu", sa_cmd_menu))

    app.add_handler(MessageHandler(
        filters.PHOTO | filters.Document.ALL, sa_handle_vision))
    app.add_handler(MessageHandler(
        filters.VIDEO | filters.AUDIO | filters.VOICE, sa_handle_media))
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND, sa_handle_msg))

    app.add_handler(CallbackQueryHandler(sa_callback))

    print("SA ── LM.ai v2.0 by SAIF HANY is running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    sa_main()
