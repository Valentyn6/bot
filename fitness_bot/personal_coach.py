"""Simple opt-in personal experiments and descriptive recommendations."""
from __future__ import annotations

from datetime import date, timedelta

EXPERIMENTS = {
    'walk': ('Прогулянка', 'Позначайте, чи була сьогодні прогулянка.', 'mood'),
    'early': ('Ранній сон', 'Увечері позначайте, чи лягли у запланований ранній час. Порівнюється настрій наступного дня.', 'mood'),
    'routine': ('Вечірній режим', 'Позначайте, чи дотрималися ввечері обраного режиму відпочинку.', 'sleep'),
}


def experiment_result(experiment, checks, moods, sleeps) -> str:
    kind = experiment['kind']
    if kind not in EXPERIMENTS:
        return 'Невідомий тип експерименту.'
    if kind in {'walk', 'early'}:
        values = {r['entry_date']: float(r['mood']) for r in moods if r['mood'] is not None}
        label = 'настрій наступного дня (із 5)' if kind == 'early' else 'настрій того дня (із 5)'
        key = lambda day: (date.fromisoformat(day) + timedelta(days=1)).isoformat() if kind == 'early' else day
    else:
        values = {r['log_date']: float(r['asleep_sec']) / 3600 for r in sleeps if r['asleep_sec'] > 0}
        label = 'тривалість сну наступної ночі (год)'
        # Health imports store sleep on the date the night starts.
        key = lambda day: day
    groups = {0: [], 1: []}
    for check in checks:
        day = key(check['log_date'])
        if day in values:
            groups[int(check['completed'])].append(values[day])
    lines = [f"🧪 <b>{EXPERIMENTS[kind][0]}</b>",
             f"{experiment['start_date']} – {experiment['end_date']} · відміток {len(checks)}",
             f"З дією {len(groups[1])} дн. · без дії {len(groups[0])} дн. з даними."]
    if min(map(len, groups.values())) >= 3:
        lines.append(f"Середнє — {label}: з дією {sum(groups[1])/len(groups[1]):.1f}, "
                     f"без дії {sum(groups[0])/len(groups[0]):.1f}.")
        lines.append('Це спостереження, зв’язок не доводить причинності.')
    else:
        lines.append('Для порівняння потрібно щонайменше 3 дні з даними в кожній групі.')
    return '\n'.join(lines)


def recommendation(today: date, sleeps, activities, habits, finance, previous_finance, muted=()):
    """Return one eligible topic and message, rotating through available observations."""
    options = []
    nights = [float(r['asleep_sec']) / 3600 for r in sleeps if r['asleep_sec'] > 0]
    if len(nights) >= 3 and sum(nights) / len(nights) < 7:
        options.append(('sleep', f"За {len(nights)} записаних ночей сон у середньому {sum(nights)/len(nights):.1f} год. "
                        'Можна запланувати трохи більше часу на відпочинок.'))
    steps = [float(r['steps']) for r in activities]
    if len(steps) >= 3:
        options.append(('steps', f"Середнє за {len(steps)} днів з активністю — {sum(steps)/len(steps):,.0f} кроків. "
                        'Якщо хочеш додати руху, спробуй коротку прогулянку.'))
    if habits.get('opportunities', 0) >= 3:
        rate = habits['completed'] / habits['opportunities']
        if rate < .6:
            options.append(('habits', 'За тиждень відмічено менш як 60% запланованих звичок. '
                            'Спробуй зосередитися на одній найважливішій.'))
    prior = {int(r['currency_code']): int(r['expenses']) for r in previous_finance}
    for row in finance:
        code = int(row['currency_code'])
        old, new = prior.get(code, 0), int(row['expenses'])
        if old > 0 and new >= old * 1.2:
            options.append(('finance', f"Витрати за 7 днів зросли на {(new-old)/old*100:.0f}% "
                            f"у валюті {code} проти попередніх 7 днів. Переглянь найбільші витрати."))
            break
    options = [(key, text) for key, text in options if key not in muted]
    if not options:
        return None
    return options[today.toordinal() % len(options)]
