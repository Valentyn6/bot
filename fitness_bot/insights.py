"""Descriptive insights from recorded data. No external services are used."""
from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from html import escape
from statistics import mean, median


def shift_month(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def sleep_patterns(sleeps, activities, sessions, reflections, food=(), habit_logs=()) -> list[str]:
    """Sleep is stored on its start date. Pair it with the following day's data."""
    nights = {date.fromisoformat(r['log_date']) + timedelta(days=1): float(r['asleep_sec']) / 3600
              for r in sleeps if 0 < float(r['asleep_sec']) <= 24 * 3600}
    steps = {date.fromisoformat(r['log_date']): float(r['steps']) for r in activities}
    mood = {date.fromisoformat(r['entry_date']): int(r['mood']) for r in reflections
            if r['mood'] is not None and 1 <= int(r['mood']) <= 5}
    calories = defaultdict(float)
    for r in food:
        multiplier = float(r['quantity']) if r['unit'] == 'шт' else float(r['quantity']) / 100
        calories[date.fromisoformat(r['log_date'])] += multiplier * float(r['calories'])
    habits = defaultdict(int)
    for r in habit_logs:
        habits[date.fromisoformat(r['log_date'])] += int(bool(r['completed']))
    result = []
    for label, values, unit in (("Кроки наступного дня", steps, "кроків"),
                                ("Настрій наступного дня", mood, "бала"),
                                ("Записані калорії наступного дня", calories, "ккал"),
                                ("Відмічені звички наступного дня", habits, "відмітки")):
        short = [values[d] for d, hours in nights.items() if hours < 7 and d in values]
        long = [values[d] for d, hours in nights.items() if hours >= 7 and d in values]
        if len(short) >= 3 and len(long) >= 3:
            result.append(f"{label}: після сну < 7 год — {mean(short):.1f} {unit} ({len(short)} дн.), "
                          f"після ≥ 7 год — {mean(long):.1f} {unit} ({len(long)} дн.).")
    # A missing training record is not evidence that no training happened.
    trained = {date.fromisoformat(r['session_date']) for r in sessions}
    short = [d in trained for d, h in nights.items() if h < 7 and d in steps]
    long = [d in trained for d, h in nights.items() if h >= 7 and d in steps]
    if trained and len(short) >= 3 and len(long) >= 3:
        result.append(f"Позначені тренування наступного дня: після < 7 год сну {sum(short)}/{len(short)}, "
                      f"після ≥ 7 год {sum(long)}/{len(long)}. Враховано дні з активністю.")
    return result


def training_progress(rows, prior_peaks=()) -> list[dict]:
    """Summarize logged weights by exercise; one maximum per day."""
    grouped = {}
    for row in rows:
        if not row['exercise_name'] or row['weight'] is None or float(row['weight']) <= 0:
            continue
        name = str(row['exercise_name']).strip()
        key = name.casefold()
        entry = grouped.setdefault(key, {'name': name, 'days': {}})
        day = str(row['session_date'])
        entry['days'][day] = max(entry['days'].get(day, 0), float(row['weight']))
    prior = {}
    for row in prior_peaks:
        key = row['exercise_name'].strip().casefold()
        prior[key] = max(prior.get(key, 0), float(row['peak']))
    result = []
    for entry in grouped.values():
        points = sorted(entry['days'].items())
        first_day, first = points[0]
        last_day, last = points[-1]
        peak = max(w for _, w in points)
        peak_day = min(d for d, w in points if w == peak)
        since_peak = sum(d >= peak_day for d, _ in points)
        plateau = (len(points) >= 3 and since_peak >= 3 and
                   (date.fromisoformat(last_day) - date.fromisoformat(peak_day)).days >= 14)
        previous = prior.get(entry['name'].casefold())
        earlier = [w for _, w in points[:-1]] + ([previous] if previous is not None else [])
        running_peak = previous
        record_in_period = False
        for _, weight in points:
            if running_peak is not None and weight > running_peak:
                record_in_period = True
            running_peak = max(running_peak or 0, weight)
        result.append({'name': entry['name'], 'first': first, 'last': last, 'peak': peak,
                       'count': len(points), 'last_day': last_day, 'plateau': plateau,
                       'new_record': record_in_period,
                       'latest_record': bool(earlier) and last > max(earlier)})
    return sorted(result, key=lambda r: r['name'].casefold())


def recurring_payments(rows, today: date, horizon: int = 30) -> list[dict]:
    """Infer only regular, similarly sized non-transfer expenses. Dates are local."""
    groups = defaultdict(list)
    for row in rows:
        name = ' '.join(str(row['description']).split())
        if name and int(row['amount_minor']) < 0:
            groups[(name.casefold(), int(row['currency_code']))].append(
                (date.fromisoformat(row['local_date']), -int(row['amount_minor']), name))
    result = []
    end = today + timedelta(days=horizon)
    for (_, currency), entries in groups.items():
        entries.sort()
        if len(entries) < 2:
            continue
        dates = [e[0] for e in entries]
        amounts = [e[1] for e in entries]
        typical = int(round(median(amounts)))
        if typical <= 0 or any(abs(a - typical) > max(100, typical * .10) for a in amounts):
            continue
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        if all(25 <= gap <= 35 for gap in gaps):
            cadence = 'місяць'
            if (today - dates[-1]).days > 40:
                continue
            n = 1
            next_day = shift_month(dates[-1], n)
            while next_day <= today:
                n += 1
                next_day = shift_month(dates[-1], n)
            while next_day <= end:
                result.append({'date': next_day, 'amount': typical, 'currency': currency,
                               'name': entries[-1][2], 'cadence': cadence})
                n += 1
                next_day = shift_month(dates[-1], n)
        elif len(gaps) >= 2 and all(6 <= gap <= 8 for gap in gaps):
            if (today - dates[-1]).days > 10:
                continue
            next_day = dates[-1] + timedelta(days=7)
            while next_day <= today:
                next_day += timedelta(days=7)
            while next_day <= end:
                result.append({'date': next_day, 'amount': typical, 'currency': currency,
                               'name': entries[-1][2], 'cadence': 'тиждень'})
                next_day += timedelta(days=7)
    return sorted(result, key=lambda r: (r['date'], r['name']))


def progress_text(progress: list[dict]) -> str:
    lines = ['🏋️ <b>Аналіз прогресу · 30 днів</b>']
    if not progress:
        return lines[0] + '\n\nНемає записаних ваг за цей період. Позначте тренування виконаним після внесення ваги.'
    for row in progress[:25]:
        delta = row['last'] - row['first']
        note = ' · 🏆 новий рекорд у періоді' if row['new_record'] else ''
        if row['plateau']:
            note += ' · без зростання максимуму ≥ 14 днів'
        lines.append(f"• <b>{escape(row['name'])}</b> · {row['first']:g} → {row['last']:g} кг "
                     f"({delta:+g}) · максимум {row['peak']:g} · {row['count']} дн.{note}")
    if len(progress) > 25:
        lines.append(f'Ще вправ: {len(progress) - 25}.')
    if any(r['plateau'] for r in progress):
        lines.append('\n💡 Для вправ без зростання перевірте техніку та відновлення. Збільшуйте вагу лише коли поточна виконується впевнено.')
    lines.append('\nПорівнюються записані ваги. Без повторень і підходів обсяг навантаження невідомий.')
    return '\n'.join(lines)
