# Expense Tracker Bot

A Telegram bot that keeps track of my spending. I tap buttons in a chat, and the bot saves each expense, sorts it by category, and shows me where my money went.

Built by Adrian Garza for Programming Fundamentals II (AI-Assisted Build Project).

## What it does

- **Cash expense**: type the amount, say what it was for, then pick a category.
- **My expenses**: see this week, this month, or the latest expenses, with totals for each category.
- **Last purchase**: shows the most recent expense I saved.
- **Delete expense**: remove any saved expense, after a confirmation.
- **Categories**: start from a default list, add my own, or untick one to remove it.
- **How it works**: a short help screen inside the chat.
- **Done**: closes the menu.

The bot edits one message as you tap, so the chat stays tidy. A week starts on Sunday at 8:00 am.

## Tools

| Tool | What it is for |
| --- | --- |
| Python | The programming language |
| python-telegram-bot 22.8 | Lets Python talk to Telegram |
| python-dotenv | Reads the secret bot token from a `.env` file |
| SQLite | A small database file that comes with Python |
| Telegram and BotFather | The chat app, and the official tool that creates a bot |
| VS Code, Git, GitHub | Writing the code, saving versions, and publishing it |
| Claude (AI) | Planning partner and tutor (see "How I used AI") |

## How it works

You tap a button in Telegram. Telegram sends it to `bot.py`, which is running on my computer and decides what to do. When something must be saved or looked up, `bot.py` asks `database.py`, and the data is stored in `expenses.db`. The reply goes back to Telegram the same way.

| File | Job |
| --- | --- |
| `bot.py` | The main program: the buttons, the messages, and what happens on each tap |
| `database.py` | Saves and loads expenses and categories |
| `categories.py` | The default category list |
| `report.py` | Builds the expense tables and decides when a week starts |
| `.gitignore` | Keeps secret and personal files off GitHub |

## Run it yourself

1. Install Python and Git.
2. In Telegram, chat with **BotFather**, send `/newbot`, and follow the steps. Copy the token it gives you.
3. Download this repository (green **Code** button, then **Download ZIP**, or `git clone`) and open the folder in a terminal.
4. Install the libraries:
   ```
   py -m pip install python-telegram-bot python-dotenv
   ```
   (On Mac or Linux, use `python3` instead of `py`.)
5. Create a file named `.env` in the project folder with one line:
   ```
   BOT_TOKEN=paste-your-token-here
   ```
6. Start the bot:
   ```
   py bot.py
   ```
7. Open your bot in Telegram and send `/start`.

The bot only answers while the terminal is open and the program is running.

## Privacy

The bot token (`.env`) and my saved expenses (`expenses.db`) are listed in `.gitignore`, so they are never uploaded to GitHub.

## How I used AI

I used Claude as a planning partner and tutor. It helped me choose Python, wrote first drafts of the code in small pieces, and explained errors. I tested every version on my own phone, chose the features, and decided what to cut when time got short. Some AI answers were wrong or needed changes. For example, it told me to run `python` but on my Windows computer the command is `py`, and its first button menu hid my own categories until I tested it and asked for a fix.

## Ideas for next

- Automatic card payments from a phone wallet
- A weekly expense table every Sunday at 8:00 am
- Clearing the chat automatically
- Running the bot 24/7 on an always-on computer
- Automated tests
