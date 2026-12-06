import html
from datetime import datetime, timedelta

FAR_FUTURE = "9999-12-31T23:59:59"   # "no end date" when asking the database

# Column widths of the text table (Date, What, Amount)
W_DATE, W_WHAT, W_AMOUNT = 6, 14, 9
LINE_WIDTH = W_DATE + 1 + W_WHAT + 1 + W_AMOUNT


def current_week_start(now=None):
    """The most recent Sunday at 8:00 am: the moment the current week began.
    Anything spent after that moment counts toward the NEXT Sunday's report."""
    now = now or datetime.now()
    days_since_sunday = (now.weekday() + 1) % 7   # Sunday -> 0, Monday -> 1 ... Saturday -> 6
    start = now - timedelta(days=days_since_sunday)
    start = start.replace(hour=8, minute=0, second=0, microsecond=0)
    if start > now:                # it's Sunday but before 8:00 am, so the week began a week ago
        start -= timedelta(days=7)
    return start


def money(amount):
    return "$" + format(amount, ",.2f")


def table_message(title, rows, max_rows=40):
    """Builds a neat message: a title, an aligned table, and totals per category.
    rows = list of (id, amount, merchant, category, created_at), oldest first."""
    heading = "<b>" + html.escape(title) + "</b>"
    if not rows:
        return heading + "\n\nNo expenses in this period yet."

    lines = [f"{'Date':<{W_DATE}} {'What':<{W_WHAT}} {'Amount':>{W_AMOUNT}}"]
    for _id, amount, merchant, _category, created_at in rows[-max_rows:]:
        when = datetime.fromisoformat(created_at).strftime("%b %d")
        what = merchant if len(merchant) <= W_WHAT else merchant[:W_WHAT - 1] + "…"
        lines.append(f"{when:<{W_DATE}} {what:<{W_WHAT}} {money(amount):>{W_AMOUNT}}")
    total = sum(row[1] for row in rows)
    label_width = W_DATE + 1 + W_WHAT
    lines.append("-" * LINE_WIDTH)
    lines.append(f"{'Total':<{label_width}} {money(total):>{W_AMOUNT}}")
    table = html.escape("\n".join(lines))

    note = ""
    if len(rows) > max_rows:
        note = f"\n(showing the latest {max_rows} of {len(rows)})"

    by_category = {}
    for row in rows:
        by_category[row[3]] = by_category.get(row[3], 0) + row[1]
    category_lines = [
        html.escape(name) + ": " + money(value)
        for name, value in sorted(by_category.items(), key=lambda item: -item[1])
    ]
    return (heading + "\n<pre>" + table + "</pre>" + note
            + "\n\n<b>By category</b>\n" + "\n".join(category_lines))