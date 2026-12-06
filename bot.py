import os
from datetime import datetime
from dotenv import load_dotenv
from telegram import (
    Update, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardRemove,
)
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters,
)

import database
import report
from categories import DEFAULT_CATEGORIES

load_dotenv()                      # opens the secret envelope (.env)
TOKEN = os.getenv("BOT_TOKEN")     # takes the password out

MAX_OPTIONS = 30     # the most categories one person can have
PAGE_SIZE = 5        # expenses shown per page in the delete list


# =====================================================================
#  Small helpers
# =====================================================================

def button(label, data):
    """One inline button. 'data' is the secret word the bot gets when it's tapped."""
    return InlineKeyboardButton(label, callback_data=data)


def in_rows(buttons, per_row=2):
    """Groups a flat list of buttons into rows (two per row)."""
    return [buttons[i:i + per_row] for i in range(0, len(buttons), per_row)]


def parse_amount(text):
    """Turns '12.50' or '$12,50' into a number. Returns None if it isn't valid."""
    try:
        amount = float(text.replace("$", "").replace(",", "."))
    except ValueError:
        return None
    return amount if 0 < amount < 1_000_000 else None


def pretty_time(iso_text):
    """'2026-10-28T19:48:57' becomes 'Oct 28, 07:48 PM'."""
    return datetime.fromisoformat(iso_text).strftime("%b %d, %I:%M %p")


def plain(name):
    """'🍔 Food' becomes 'food' (used to spot duplicate categories)."""
    return name.split(" ", 1)[-1].lower()


def cancel_flows(context):
    """Throws away every half-finished task (the 'sticky notes')."""
    for key in ("quiz", "pending", "mode", "cash"):
        context.user_data.pop(key, None)


async def safe_delete(bot, chat_id, message_id):
    """Deletes a message. If it can't (already gone, too old), that's fine."""
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except TelegramError:
        pass


async def show(context, chat_id, text, keyboard, parse_mode=None):
    """Shows a screen. It EDITS the one message the bot keeps on screen,
    so the chat doesn't fill up. If there is no such message, it sends one."""
    panel_id = context.user_data.get("panel_id")
    if panel_id is not None:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id, message_id=panel_id, text=text,
                reply_markup=keyboard, parse_mode=parse_mode,
            )
            return
        except BadRequest as error:
            if "not modified" in str(error).lower():
                return          # the screen is already exactly like this
            # otherwise the old message is gone, so send a new one below
    message = await context.bot.send_message(
        chat_id=chat_id, text=text, reply_markup=keyboard, parse_mode=parse_mode,
    )
    context.user_data["panel_id"] = message.message_id


# =====================================================================
#  Keyboards (the buttons under each screen)
# =====================================================================

def home_keyboard():
    return InlineKeyboardMarkup([
        [button("➕ Cash expense", "cash"), button("📋 My expenses", "list")],
        [button("🧾 Last purchase", "last"), button("🗑️ Delete expense", "dp:0")],
        [button("⚙️ Categories", "cats"), button("❓ How it works", "help")],
        [button("✅ Done", "done")],
    ])


def cancel_keyboard():
    return InlineKeyboardMarkup([[button("❌ Cancel", "home")]])


def category_keyboard(categories):
    buttons = [button(name, f"cat:{i}") for i, name in enumerate(categories)]
    rows = in_rows(buttons)
    rows.append([button("❌ Cancel", "home")])
    return InlineKeyboardMarkup(rows)


# =====================================================================
#  Screens
# =====================================================================

HELP_TEXT = (
    "📖 How this bot works\n\n"
    "💳 Card payments: once your phone is connected, each purchase will show up "
    "here and you just tap a category. (Coming soon)\n\n"
    "💵 Cash: tap ➕ Cash expense, type the amount, type what it was for, "
    "and pick a category.\n\n"
    "📋 See everything: My expenses shows this week, this month, or your latest 20.\n\n"
    "🗑️ Mistakes: Delete expense lets you remove any of your latest purchases.\n\n"
    "⚙️ Categories: add your own, or remove ones with a typo or that you "
    "don't need anymore.\n\n"
    "📊 Every Sunday at 8:00 am I will send your weekly table. A week runs from "
    "Sunday 8:00 am to the next Sunday 8:00 am, so anything you spend after "
    "8:00 am on a Sunday counts toward the following report. (Coming soon)\n\n"
    "🧹 Every 30 minutes I will clean up this chat so your expenses are not "
    "left on screen. (Coming soon)"
)


async def show_help(context, chat_id):
    await show(context, chat_id, HELP_TEXT,
               InlineKeyboardMarkup([[button("✅ Understood", "understood")]]))


async def open_menu(context, chat_id, user_id, notice=None):
    """The home screen. A first-time person goes to the category quiz instead."""
    if not database.get_categories(user_id):
        await open_quiz(context, chat_id, user_id, first=True)
        return
    text = "🏠 Expense Tracker\nWhat would you like to do?"
    if notice:
        text = notice + "\n\n" + text
    await show(context, chat_id, text, home_keyboard())


# ---------------- Categories (the quiz) ----------------

def quiz_text(notice=None):
    text = (
        "🧭 Your categories\n\n"
        "Tap the ones you spend money on (✅ = included).\n"
        "Don't see yours? Just type its name and send it, and I'll add it to this list.\n"
        "Made a typo, or don't need one anymore? Tap it to untick it, then press Save."
    )
    return notice + "\n\n" + text if notice else text


def quiz_keyboard(quiz):
    buttons = []
    for i, name in enumerate(quiz["options"]):
        mark = "✅ " if i in quiz["selected"] else ""
        buttons.append(button(mark + name, f"qz:{i}"))
    rows = in_rows(buttons)
    last_row = [button("💾 Save", "qzsave")]
    if not quiz["first"]:
        last_row.append(button("❌ Cancel", "home"))
    rows.append(last_row)
    return InlineKeyboardMarkup(rows)


async def open_quiz(context, chat_id, user_id, first):
    existing = database.get_categories(user_id)
    custom = [name for name in existing if name not in DEFAULT_CATEGORIES]
    options = list(DEFAULT_CATEGORIES) + custom      # the person's own ones are shown too
    selected = {i for i, name in enumerate(options) if name in existing}
    # Sticky note: the options on screen and which ones are ticked
    context.user_data["quiz"] = {"options": options, "selected": selected, "first": first}
    await show(context, chat_id, quiz_text(), quiz_keyboard(context.user_data["quiz"]))


async def quiz_toggle(context, chat_id, user_id, index):
    quiz = context.user_data.get("quiz")
    if quiz is None or index >= len(quiz["options"]):
        await open_menu(context, chat_id, user_id, "That screen expired.")
        return
    if index in quiz["selected"]:
        quiz["selected"].remove(index)      # untick = remove it from my list
    else:
        quiz["selected"].add(index)
    await show(context, chat_id, quiz_text(), quiz_keyboard(quiz))


async def quiz_add_custom(context, chat_id, text):
    """The person typed a new category name while the quiz is open."""
    quiz = context.user_data["quiz"]
    if not 1 <= len(text) <= 20:
        notice = "⚠️ Please use a name between 1 and 20 characters."
    else:
        match = None
        for i, name in enumerate(quiz["options"]):
            if plain(name) == text.lower():
                match = i
        if match is not None:
            quiz["selected"].add(match)
            notice = f"✅ {quiz['options'][match]} is already in the list, so I ticked it."
        elif len(quiz["options"]) >= MAX_OPTIONS:
            notice = "⚠️ That is the maximum number of categories."
        else:
            name = "📌 " + text[0].upper() + text[1:]
            quiz["options"].append(name)
            quiz["selected"].add(len(quiz["options"]) - 1)
            notice = f"➕ Added {name}"
    await show(context, chat_id, quiz_text(notice), quiz_keyboard(quiz))


async def quiz_save(context, chat_id, user_id):
    quiz = context.user_data.get("quiz")
    if quiz is None:
        await open_menu(context, chat_id, user_id, "That screen expired.")
        return
    chosen = [quiz["options"][i] for i in sorted(quiz["selected"])]
    database.save_categories(user_id, chosen)
    context.user_data.pop("quiz", None)      # throw the sticky note away
    await open_menu(context, chat_id, user_id, f"🎉 Saved! You have {len(chosen)} categories.")


# ---------------- Cash expense (one message that changes) ----------------

CASH_AMOUNT_TEXT = "💵 Cash expense\n\nHow much did you spend?\nType the amount, for example: 12.50"


async def start_cash(context, chat_id, user_id):
    if not database.get_categories(user_id):
        await open_menu(context, chat_id, user_id)
        return
    context.user_data["mode"] = "cash_amount"
    await show(context, chat_id, CASH_AMOUNT_TEXT, cancel_keyboard())


async def cash_amount_received(context, chat_id, text):
    amount = parse_amount(text)
    if amount is None:
        await show(
            context, chat_id,
            f"⚠️ I couldn't read “{text[:15]}” as an amount. Use a number above 0.\n\n"
            + CASH_AMOUNT_TEXT,
            cancel_keyboard(),
        )
        return
    context.user_data["cash"] = {"amount": amount}
    context.user_data["mode"] = "cash_what"
    await show(
        context, chat_id,
        f"💵 ${amount:.2f}\n\nWhat was it for?\nType it, for example: Tacos",
        cancel_keyboard(),      # only THIS step has a Cancel button
    )


async def cash_what_received(context, chat_id, user_id, text):
    cash = context.user_data.get("cash")
    if cash is None:
        await start_cash(context, chat_id, user_id)
        return
    categories = database.get_categories(user_id)
    merchant = text[:40]
    # Sticky note: remember this expense until the person taps a category
    context.user_data["pending"] = {
        "amount": cash["amount"], "merchant": merchant, "choices": categories,
    }
    context.user_data.pop("mode", None)
    context.user_data.pop("cash", None)
    await show(
        context, chat_id,
        f"💳 ${cash['amount']:.2f} · {merchant}\n\nPick a category:",
        category_keyboard(categories),
    )


async def category_chosen(context, chat_id, user_id, index):
    pending = context.user_data.get("pending")
    if pending is None or index >= len(pending["choices"]):
        await open_menu(context, chat_id, user_id,
                        "That expense expired. Tap ➕ Cash expense to try again.")
        return
    category = pending["choices"][index]
    database.add_expense(user_id, pending["amount"], pending["merchant"], category)
    context.user_data.pop("pending", None)    # throw the sticky note away
    await open_menu(
        context, chat_id, user_id,
        f"✅ Saved: ${pending['amount']:.2f} · {pending['merchant']} · {category}",
    )


# ---------------- Last purchase and My expenses ----------------

async def show_last(context, chat_id, user_id):
    row = database.get_last_expense(user_id)
    if row is None:
        notice = "No expenses yet."
    else:
        amount, merchant, category, created_at = row
        notice = (f"🧾 Last purchase\n{merchant} · ${amount:.2f} · {category}\n"
                  f"🕒 {pretty_time(created_at)}")
    await open_menu(context, chat_id, user_id, notice)


async def show_list_menu(context, chat_id):
    keyboard = InlineKeyboardMarkup([
        [button("📅 This week", "view:week"), button("🗓️ This month", "view:month")],
        [button("🔢 Latest 20", "view:latest")],
        [button("🏠 Menu", "home")],
    ])
    await show(context, chat_id, "📋 My expenses\n\nWhich period would you like to see?", keyboard)


async def show_expenses(context, chat_id, user_id, period):
    now = datetime.now()
    if period == "week":
        start = report.current_week_start(now)
        rows = database.get_expenses_between(
            user_id, start.isoformat(timespec="seconds"), report.FAR_FUTURE)
        title = "This week (since " + start.strftime("%a %b %d, %I:%M %p") + ")"
    elif period == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        rows = database.get_expenses_between(
            user_id, start.isoformat(timespec="seconds"), report.FAR_FUTURE)
        title = now.strftime("%B %Y")
    else:
        rows = list(reversed(database.get_recent_expenses(user_id, 20)))
        title = "Latest 20 expenses"
    keyboard = InlineKeyboardMarkup([[button("⬅️ Back", "list"), button("🏠 Menu", "home")]])
    await show(context, chat_id, report.table_message(title, rows), keyboard, parse_mode="HTML")


# ---------------- Delete any expense ----------------

async def show_delete_list(context, chat_id, user_id, page, notice=None):
    total = database.count_expenses(user_id)
    if total == 0:
        await open_menu(context, chat_id, user_id, notice or "No expenses to delete yet.")
        return
    last_page = (total - 1) // PAGE_SIZE
    page = max(0, min(page, last_page))
    rows = database.get_recent_expenses(user_id, PAGE_SIZE, page * PAGE_SIZE)

    keyboard = []
    for expense_id, amount, merchant, _category, created_at in rows:
        when = datetime.fromisoformat(created_at).strftime("%b %d")
        label = f"{when} · {merchant[:16]} · ${amount:.2f}"
        keyboard.append([button(label, f"dsel:{expense_id}:{page}")])
    arrows = []
    if page > 0:
        arrows.append(button("◀ Newer", f"dp:{page - 1}"))
    if page < last_page:
        arrows.append(button("Older ▶", f"dp:{page + 1}"))
    if arrows:
        keyboard.append(arrows)
    keyboard.append([button("🏠 Menu", "home")])

    text = (f"🗑️ Delete an expense\n\nTap the one you want to remove:\n"
            f"(page {page + 1} of {last_page + 1})")
    if notice:
        text = notice + "\n\n" + text
    await show(context, chat_id, text, InlineKeyboardMarkup(keyboard))


async def confirm_delete(context, chat_id, user_id, expense_id, page):
    row = database.get_expense(user_id, expense_id)
    if row is None:
        await show_delete_list(context, chat_id, user_id, page, "That expense was already removed.")
        return
    amount, merchant, category, created_at = row
    text = (f"Remove this expense?\n\n🧾 {merchant} · ${amount:.2f} · {category}\n"
            f"🕒 {pretty_time(created_at)}")
    keyboard = InlineKeyboardMarkup([[
        button("🗑️ Yes, remove it", f"dyes:{expense_id}:{page}"),
        button("Keep it", f"dp:{page}"),
    ]])
    await show(context, chat_id, text, keyboard)


async def do_delete(context, chat_id, user_id, expense_id, page):
    row = database.get_expense(user_id, expense_id)
    if row is None:
        notice = "That expense was already removed."
    else:
        database.delete_expense(user_id, expense_id)
        amount, merchant, _category, _created_at = row
        notice = f"↩️ Removed: {merchant} · ${amount:.2f}"
    await show_delete_list(context, chat_id, user_id, page, notice)


# =====================================================================
#  The three "doors" into the bot: /start, a button tap, typed text
# =====================================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    database.save_user(user_id, chat_id)

    # Tidy up: remove the typed /start, the old menu message, and the old bottom keyboard
    await safe_delete(context.bot, chat_id, update.message.message_id)
    old_panel = context.user_data.pop("panel_id", None)
    if old_panel is not None:
        await safe_delete(context.bot, chat_id, old_panel)
    cleaner = await context.bot.send_message(chat_id, "🧹", reply_markup=ReplyKeyboardRemove())
    await safe_delete(context.bot, chat_id, cleaner.message_id)
    cancel_flows(context)

    if database.get_categories(user_id):
        await open_menu(context, chat_id, user_id)       # returning person: straight to the menu
    else:
        await show_help(context, chat_id)                # new person: how it works first


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """The receptionist for every button tap."""
    query = update.callback_query
    chat_id = query.message.chat_id
    user_id = update.effective_user.id
    action, _, arg = query.data.partition(":")

    # Pressing Save with nothing ticked: show a small warning pop-up instead
    quiz = context.user_data.get("quiz")
    if action == "qzsave" and quiz is not None and not quiz["selected"]:
        await query.answer("Pick at least one category first 🙂", show_alert=True)
        return
    await query.answer()    # tells Telegram "button press received"

    context.user_data["panel_id"] = query.message.message_id   # this is now our one message
    if action not in ("qz", "qzsave", "cat"):
        cancel_flows(context)      # moving to another screen cancels anything unfinished

    if action == "home":
        await open_menu(context, chat_id, user_id)
    elif action == "done":
        await show(context, chat_id,
                   "👋 Closed. Tap the button whenever you want the menu again.",
                   InlineKeyboardMarkup([[button("🏠 Open menu", "home")]]))
    elif action == "help":
        await show_help(context, chat_id)
    elif action == "understood":
        if database.get_categories(user_id):
            await open_menu(context, chat_id, user_id)
        else:
            await open_quiz(context, chat_id, user_id, first=True)
    elif action == "cats":
        await open_quiz(context, chat_id, user_id, first=False)
    elif action == "qz":
        await quiz_toggle(context, chat_id, user_id, int(arg))
    elif action == "qzsave":
        await quiz_save(context, chat_id, user_id)
    elif action == "cash":
        await start_cash(context, chat_id, user_id)
    elif action == "cat":
        await category_chosen(context, chat_id, user_id, int(arg))
    elif action == "last":
        await show_last(context, chat_id, user_id)
    elif action == "list":
        await show_list_menu(context, chat_id)
    elif action == "view":
        await show_expenses(context, chat_id, user_id, arg)
    elif action == "dp":
        await show_delete_list(context, chat_id, user_id, int(arg))
    elif action == "dsel":
        expense_id, page = arg.split(":")
        await confirm_delete(context, chat_id, user_id, int(expense_id), int(page))
    elif action == "dyes":
        expense_id, page = arg.split(":")
        await do_delete(context, chat_id, user_id, int(expense_id), int(page))
    else:
        await open_menu(context, chat_id, user_id)


async def text_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """The host: decides what a typed message is for."""
    message = update.effective_message
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    text = message.text.strip()
    await safe_delete(context.bot, chat_id, message.message_id)   # keeps the chat tidy

    mode = context.user_data.get("mode")
    if "quiz" in context.user_data:
        await quiz_add_custom(context, chat_id, text)
    elif mode == "cash_amount":
        await cash_amount_received(context, chat_id, text)
    elif mode == "cash_what":
        await cash_what_received(context, chat_id, user_id, text)
    else:
        await open_menu(context, chat_id, user_id, "Please use the buttons 👇")


# =====================================================================
#  Start the bot
# =====================================================================

async def post_init(application):
    # Adds a "Menu" button next to the text box that opens the bot with one tap
    await application.bot.set_my_commands([BotCommand("start", "🏠 Open the menu")])


def main():
    database.setup_database()
    app = Application.builder().token(TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_received))
    app.run_polling()


if __name__ == "__main__":
    main()