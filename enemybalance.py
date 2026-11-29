"""The enemy editor's balance warnings (step 16a). They never stop you saving.

    notes = balance(enemy, others, start)      # [(warning?, text)]
    peak = bullet_peak(pattern, strength)      # most bullets at once (slow: run it in a thread)

enemy: a battle.EnemyDef (the draft), others: the world's other EnemyDefs, start: the
stats a new character has in the world at LV 1 (at, df, max_hp; GameState.stat). Each
note is (True, text) for a warning and (False, text) for something good to know.

How the estimates are made, so they can be trusted (and so they stay true):
    turns to defeat   FIGHT with good timing (the bar's accuracy 0.8, as battle.Fight
                      does it), the extra 0 to 2 counted as 1, once a turn, alone
    turns to spare    ACTing with its best ACT once a turn (mercy effects count too)
    the bullet limit  each attack played at the strength the battle would give it
                      (bullets.MAX_BULLETS), with a heart that doesn't move
    rewards           compared with the middle value of the world's other enemies
"""
import math

from bullets import CENTER, MAX_BULLETS, STEP, Wave

GOOD_TIMING = 0.8
LONG_FIGHT = 20        # turns to defeat at LV 1: more than this is a warning
REWARD_FACTOR = 3      # this many times the others' middle value is "far more"


def strength_of(enemy, attack):
    """The strength a battle gives one of its attacks (battle.Fight.attacks, one enemy)."""
    return attack.strength if attack.strength is not None else 0.6 + enemy.attack / 8


def turns_to_defeat(enemy, at):
    base = max(1, at - enemy.defense)
    damage = max(1, round(base * (0.5 + 1.7 * GOOD_TIMING)) + 1)
    return math.ceil(enemy.hp / damage), damage


def best_mercy(enemy):
    """(mercy a turn, the ACT's name) for its best ACT, or (0, None)."""
    best = (0, None)
    for act in enemy.acts:
        mercy = act.mercy + sum(v for k, v in act.effects if k == "mercy")
        if mercy > best[0]:
            best = (mercy, act.name)
    return best


def balance(enemy, others=(), start=None):
    start = start or {"at": 10, "df": 10, "max_hp": 20}
    notes = []
    turns, damage = turns_to_defeat(enemy, start["at"])
    text = (f"About {turns} turn{'s' if turns != 1 else ''} to defeat at LV 1 "
            f"(AT {start['at']}, {damage} damage a hit with good timing).")
    notes.append((turns > LONG_FIGHT, text + (" That's a long fight." if turns > LONG_FIGHT else "")))
    if enemy.spareable:
        mercy, name = best_mercy(enemy)
        if mercy <= 0:
            notes.append((True, "No ACT gives mercy, so it can only be spared with Pacify."))
        else:
            acts = math.ceil(enemy.spare_at / mercy)
            notes.append((False, f"Spared after {acts} {name}{'s' if acts != 1 else ''} "
                                 f"({mercy} mercy each, {enemy.spare_at} needed)."))
    else:
        notes.append((False, "It can't be spared: it has to be defeated (or run from)."))
    hit = max(1, enemy.attack - start["df"] // 5)
    notes.append((hit * 3 >= start["max_hp"], f"A hit takes {hit} HP at LV 1 ({start['max_hp']} HP)."
                  + (" Three hits and you're down." if hit * 3 >= start["max_hp"] else "")))
    others = [o for o in others if o.id != enemy.id]
    for key, label in (("exp", "EXP"), ("money", "money")):
        values = sorted(getattr(o, key) for o in others)
        if not values:
            continue
        middle = values[len(values) // 2]
        mine = getattr(enemy, key)
        if mine > REWARD_FACTOR * max(1, middle):
            notes.append((True, f"It gives far more {label} ({mine}) than the world's other enemies "
                                f"(about {middle})."))
    return notes


def bullet_peak(pattern, strength, seed=1):
    """The most bullets on screen at once when it plays (with a heart that doesn't move)."""
    wave = Wave([(pattern, strength, None)], seed=seed, center=CENTER)
    peak = 0
    while not wave.done:
        wave.run_to(wave.time + STEP)
        peak = max(peak, len(wave.bullets))
        if peak >= MAX_BULLETS:
            break
    return peak


def over_limit(peak):
    return peak >= MAX_BULLETS


def limit_warning(name, strength, peak):
    return (f"{name} at strength {strength:.1f} reaches the {MAX_BULLETS}-bullet limit: "
            "any more are left out.") if over_limit(peak) else None
