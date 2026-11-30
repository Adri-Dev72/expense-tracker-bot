import os
from datetime import datetime
from dotenv import load_dotenv
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup,
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters,
)

import database
from categories import DEFAULT_CATEGORIES

load_dotenv()                      # opens the secret envelope (.env)
TOKEN = os.getenv("BOT_TOKEN")     # takes the password out

# ------------- The menu: buttons that stay at the bottom of the chat -------------
BTN_CASH = "➕ Cash expense"
BTN_LAST = "🧾 Last purchase"
BTN_UNDO = "↩️ Undo last"
BTN_CATS = "⚙️ My categories"
MENU_LABELS = [BTN_CASH, BTN_LAST, BTN_UNDO, BTN_CATS]


def main_menu():
    return ReplyKeyboardMarkup(
        [[BTN_CASH, BTN_LAST], [BTN_UNDO, BTN_CATS]],
        resize_keyboard=True,   # makes the buttons a comfortable size
        is_persistent=True,     # keeps them visible all the time
    )


def cancel_button():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("❌ Cancel", callback_data="cancel")]]
    )


# ---------------- Small helpers ----------------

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


def cancel_flows(context):
    """Throws away every half-finished task (the 'sticky notes')."""
    for key in ("setup", "pending", "mode", "cash"):
        context.user_data.pop(key, None)


def category_keyboard(categories):
    """One button per category, plus a Cancel button."""
    buttons = [
        InlineKeyboardButton(name, callback_data=f"cat:{i}")
        for i, name in enumerate(categories)
    ]
    rows = in_rows(buttons)
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


# ---------------- Setup quiz ----------------

def pick_keyboard(selected):
    """The quiz buttons. A ✅ shows next to categories already tapped."""
    buttons = []
    for i, name in enumerate(DEFAULT_CATEGORIES):
        mark = "✅ " if i in selected else ""
        buttons.append(InlineKeyboardButton(mark + name, callback_data=f"pick:{i}"))
    rows = in_rows(buttons)
    rows.append([InlineKeyboardButton("➡️ Done", callback_data="pickdone")])
    return InlineKeyboardMarkup(rows)


async def begin_setup(message, context, user_id):
    # If the person already has categories, start with those already ticked
    existing = database.get_categories(user_id)
    selected = {i for i, name in enumerate(DEFAULT_CATEGORIES) if name in existing}
    custom = [name for name in existing if name not in DEFAULT_CATEGORIES]
    # Sticky note: what they picked so far and which step they're on
    context.user_data["setup"] = {"selected": selected, "custom": custom, "typing": False}
    await message.reply_text(
        "Let's choose your categories 🧭\n\n"
        "Tap everything you spend money on, then press Done.",
        reply_markup=pick_keyboard(selected),
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cancel_flows(context)
    user_id = update.effective_user.id
    if database.get_categories(user_id):
        await update.message.reply_text(
            "👋 Welcome back! Use the buttons below.", reply_markup=main_menu()
        )
    else:
        await update.message.reply_text("👋 Hi! I'm your expense bot.")
        await begin_setup(update.message, context, user_id)


async def pick_toggled(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """A category button was tapped: turn its ✅ on or off."""
    query = update.callback_query
    await query.answer()
    state = context.user_data.get("setup")
    if state is None:
        await query.edit_message_text("This setup expired. Tap ⚙️ My categories to start again.")
        return
    index = int(query.data.split(":")[1])
    if index in state["selected"]:
        state["selected"].remove(index)
    else:
        state["selected"].add(index)
    await query.edit_message_reply_markup(reply_markup=pick_keyboard(state["selected"]))


async def pick_done(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Done with the buttons: now ask for custom categories."""
    query = update.callback_query
    state = context.user_data.get("setup")
    if state is None:
        await query.answer()
        await query.edit_message_text("This setup expired. Tap ⚙️ My categories to start again.")
        return
    if not state["selected"]:
        await query.answer("Pick at least one category first 🙂", show_alert=True)
        return
    await query.answer()
    state["typing"] = True
    await query.edit_message_text(
        "Anything else you spend on that wasn't in the list?\n\n"
        "Type its name (for example: Pets) and send it. "
        "When you're finished, tap Done.",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("✅ Done", callback_data="setupdone")]]
        ),
    )


async def add_custom_category(message, state, text):
    """Saves a typed category name into the quiz's sticky note."""
    if not 1 <= len(text) <= 20:
        await message.reply_text("Please use a name between 1 and 20 characters.")
        return
    name = "📌 " + text[0].upper() + text[1:]
    if name.lower() in [c.lower() for c in state["custom"]]:
        await message.reply_text("You already added that one 🙂")
        return
    state["custom"].append(name)
    await message.reply_text(f"➕ Added {name}\nType another one, or tap Done above.")


async def setup_done(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Quiz finished: save the list for this person and show the menu."""
    query = update.callback_query
    await query.answer()
    state = context.user_data.get("setup")
    if state is None:
        await query.edit_message_text("This setup expired. Tap ⚙️ My categories to start again.")
        return
    chosen = [DEFAULT_CATEGORIES[i] for i in sorted(state["selected"])] + state["custom"]
    database.save_categories(update.effective_user.id, chosen)
    del context.user_data["setup"]   # throw the sticky note away
    await query.edit_message_text("🎉 All set! Your categories:\n\n" + "\n".join(chosen))
    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text="Use the buttons below anytime 👇",
        reply_markup=main_menu(),
    )


# ---------------- Reading what the person types or taps ----------------

async def text_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """The receptionist: decides where each typed message should go."""
    message = update.effective_message
    text = message.text.strip()

    # 1) A menu button was tapped (the buttons send their label as text)
    if text in MENU_LABELS:
        await menu_tapped(update, context, text)
        return

    # 2) The setup quiz is waiting for a custom category name
    state = context.user_data.get("setup")
    if state is not None and state["typing"]:
        await add_custom_category(message, state, text)
        return

    # 3) The cash flow is waiting for an amount or a description
    mode = context.user_data.get("mode")
    if mode == "cash_amount":
        await cash_amount_received(update, context, text)
    elif mode == "cash_what":
        await cash_what_received(update, context, text)
    else:
        await message.reply_text("Please use the buttons below 👇", reply_markup=main_menu())


async def menu_tapped(update: Update, context: ContextTypes.DEFAULT_TYPE, label):
    cancel_flows(context)   # tapping a menu button always cancels any unfinished task
    message = update.effective_message
    user_id = update.effective_user.id

    if label == BTN_CATS:
        await begin_setup(message, context, user_id)
        return
    if not database.get_categories(user_id):
        await message.reply_text("Let's choose your categories first 🧭")
        await begin_setup(message, context, user_id)
        return

    if label == BTN_CASH:
        context.user_data["mode"] = "cash_amount"
        await message.reply_text(
            "💵 How much did you spend?\nType the amount, for example: 12.50",
            reply_markup=cancel_button(),
        )
    elif label == BTN_LAST:
        row = database.get_last_expense(user_id)
        if row is None:
            await message.reply_text("No expenses yet. Tap ➕ Cash expense to add one.")
            return
        amount, merchant, category, created_at = row
        await message.reply_text(
            f"🧾 Last purchase: {merchant} · ${amount:.2f} · {category}\n"
            f"🕒 {pretty_time(created_at)}"
        )
    elif label == BTN_UNDO:
        row = database.get_last_expense(user_id)
        if row is None:
            await message.reply_text("Nothing to undo yet.")
            return
        amount, merchant, category, created_at = row
        await message.reply_text(
            f"Remove your last purchase?\n\n🧾 {merchant} · ${amount:.2f} · {category}",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🗑️ Yes, remove it", callback_data="undo:yes"),
                InlineKeyboardButton("Keep it", callback_data="undo:no"),
            ]]),
        )


# ---------------- Cash expense (guided) ----------------

async def cash_amount_received(update, context, text):
    amount = parse_amount(text)
    if amount is None:
        await update.effective_message.reply_text(
            "I need a number above 0, like 12.50. Try again 🙂",
            reply_markup=cancel_button(),
        )
        return
    context.user_data["cash"] = {"amount": amount}
    context.user_data["mode"] = "cash_what"
    await update.effective_message.reply_text(
        f"💵 ${amount:.2f}\nWhat was it for? For example: Tacos",
        reply_markup=cancel_button(),
    )


async def cash_what_received(update, context, text):
    amount = context.user_data["cash"]["amount"]
    merchant = text[:40]
    categories = database.get_categories(update.effective_user.id)
    # Sticky note: remember this expense until the person taps a category
    context.user_data["pending"] = {
        "amount": amount, "merchant": merchant, "choices": categories,
    }
    context.user_data.pop("mode", None)
    context.user_data.pop("cash", None)
    await update.effective_message.reply_text(
        f"💳 ${amount:.2f} · {merchant}\nPick a category:",
        reply_markup=category_keyboard(categories),
    )


async def category_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Runs when the person taps a category button."""
    query = update.callback_query
    await query.answer()   # tells Telegram "button press received"

    pending = context.user_data.get("pending")
    index = int(query.data.split(":", 1)[1])
    if pending is None or index >= len(pending["choices"]):
        await query.edit_message_text("That expense expired. Tap ➕ Cash expense to try again.")
        return

    category = pending["choices"][index]
    database.add_expense(
        update.effective_user.id, pending["amount"], pending["merchant"], category
    )
    del context.user_data["pending"]   # throw the sticky note away
    await query.edit_message_text(
        f"✅ Saved: ${pending['amount']:.2f} · {pending['merchant']} · {category}"
    )


async def undo_answered(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """The person answered 'Remove it?' with Yes or Keep."""
    query = update.callback_query
    await query.answer()
    if query.data == "undo:no":
        await query.edit_message_text("👍 Kept it.")
        return
    removed = database.delete_last_expense(update.effective_user.id)
    if removed is None:
        await query.edit_message_text("Nothing to remove.")
        return
    amount, merchant = removed
    await query.edit_message_text(f"↩️ Removed: {merchant} · ${amount:.2f}")


async def cancelled(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    cancel_flows(context)
    await query.edit_message_text("❌ Cancelled.")


# ---------------- Start the bot ----------------
database.setup_database()
app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CallbackQueryHandler(pick_toggled, pattern="^pick:"))
app.add_handler(CallbackQueryHandler(pick_done, pattern="^pickdone$"))
app.add_handler(CallbackQueryHandler(setup_done, pattern="^setupdone$"))
app.add_handler(CallbackQueryHandler(category_chosen, pattern="^cat:"))
app.add_handler(CallbackQueryHandler(undo_answered, pattern="^undo:"))
app.add_handler(CallbackQueryHandler(cancelled, pattern="^cancel$"))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_received))
app.run_polling()