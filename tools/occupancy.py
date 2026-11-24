#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Occupancy: do the declarations on disk agree about who works where?

    python3 tools/occupancy.py

A room (`workspaces/<room>/workspace.yaml`) declares its posts, its occupant and its session. A
persona (`personas/<who>/persona.yaml`) lists the posts it believes it holds. The ticket office
(`workspaces/ticket-office/tickets/*.json`) names the post that owns each ticket. All of it sits
on disk all the time, and nothing forces any of it to agree.

THE FACTS IT MEASURES, each a comparison of strings on disk with no judgement in it:

  unreadable   a card or ticket that does not parse, so nothing it says can be compared
  no persona   a room's `occupant:` names no directory under personas/ holding a persona.yaml
  empty room   a `status: live` room with no occupant and no `unoccupied:` reason
  collisions   two rooms claiming one session name
  posts        a persona card claims a post while every room declaring that post names
               somebody else
  tickets      an open ticket owned by a post that no live, occupied room declares

WHAT IT NEVER DECIDES: which side of a disagreement is wrong. A room may be lent, a post may be
held from outside the room that declares it. That is a decision for whoever holds the room. What
is never acceptable is nobody knowing, so every pair is reported and none is picked.

A declaration is not a mechanism. Which persona a live session actually has in its hands is a
fact about the runtime, which this repository does not contain, so a check of the cards cannot
see it. Said here because a check that stays silent about what it cannot see gets read as
covering it.

Needs PyYAML, because the cards use real YAML (folded text, nested maps, inline lists) and a
hand-written subset parser would misread the first card that uses more than it expects, silently.
"""

import glob
import io
import json
import os
import sys

import repo

ROOT = repo.root(__file__)

try:
    import yaml
except ImportError:
    sys.stderr.write('NOT ESTABLISHED: occupancy.py reads the cards with PyYAML, which is not '
                     'installed (pip install pyyaml). Nothing was checked.\n')
    raise SystemExit(2)

TICKETS = os.path.join(ROOT, 'workspaces', 'ticket-office', 'tickets', '*.json')


def cards(pattern):
    """{directory name: card} and [(file, why it could not be read)].

    A card that does not parse is REPORTED, never skipped. A checker that quietly passes over
    what it cannot read reports nothing, and nothing reads exactly like clean."""
    good, bad = {}, []
    for path in sorted(glob.glob(os.path.join(ROOT, pattern))):
        rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
        try:
            data = yaml.safe_load(io.open(path, encoding='utf-8'))
        except Exception as e:
            bad.append((rel, str(e).split('\n')[0]))
            continue
        if not isinstance(data, dict):
            bad.append((rel, 'not a mapping'))
            continue
        good[os.path.basename(os.path.dirname(path))] = data
    return good, bad


def listed(value):
    """Posts as a list, whether the card writes `a, b` or a YAML list."""
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    return [x.strip() for x in str(value or '').split(',') if x.strip()]


def reason(value):
    """The reason an `unoccupied:` field gives, or None.

    Never a bare `true`: a silent empty room reads exactly like a forgotten one, so the field
    must hold text, either itself or under `why:`. Whether the reason is a GOOD one is judgement
    and is not measured."""
    if isinstance(value, dict):
        value = value.get('why')
    return value.strip() if isinstance(value, str) and value.strip() else None


def no_persona(rooms, people):
    """Rooms whose occupant is not a persona of this complex.

    The post office routes a room's posts to its occupant. A name with no card behind it has no
    memory, no mailbox and no clearance, so every ticket routed there lands on nobody while the
    room reads as held."""
    return [(room, str(d['occupant'])) for room, d in sorted(rooms.items())
            if d.get('occupant') and str(d['occupant']) not in people]


def empty_live(rooms):
    """Live rooms with no occupant and no stated reason.

    A room may run as a service rather than a being, but then it must SAY so in `unoccupied:`.
    Without the field a genuine hole and a deliberate service look identical, and the real holes
    get buried among the deliberate ones."""
    return [room for room, d in sorted(rooms.items())
            if d.get('status') == 'live' and not d.get('occupant')
            and not reason(d.get('unoccupied'))]


def collisions(rooms):
    """Session names claimed by more than one room.

    A room's session is named by its `session:` field, or by its occupant when it declares none.
    This is the one that bit hardest. Two rooms declared the same session name, and the launcher
    answered the second with "already up", silently, so the second room never started. Both
    were personal rooms holding the health records of two different living people. A message sent
    to that session reached whichever room happened to be up, with the other person's records
    mounted, which walked straight around the per-room isolation that exists to stop exactly
    that."""
    by = {}
    for room, d in sorted(rooms.items()):
        name = d.get('session') or d.get('occupant')
        if name:
            by.setdefault(str(name), []).append(room)
    return [(name, owners) for name, owners in sorted(by.items()) if len(owners) > 1]


def post_conflicts(rooms, people):
    """(persona, post, rooms declaring it, their occupants) where the card and the rooms disagree.

    Twice a room named one occupant while a different persona's card claimed the room's post, and
    both times the two declarations disagreed for weeks. Both were found by an ad-hoc script
    written twice, which is the definition of something that should be a check.

    Posts that NO room declares are not reported. A post can be real and roomless, and the card
    is the only place such a post can live; calling that a conflict would be inventing one.

    A check whose only evidence is a pass has shown nothing, so this was run on a throwaway tree
    before it was trusted. One card claimed a post its room gives to somebody else and also a
    roomless post: it caught the first and ignored the second."""
    held_by, declared_in = {}, {}
    for room, d in rooms.items():
        for post in listed(d.get('post')):
            held_by.setdefault(post, set()).add(str(d.get('occupant') or ''))
            declared_in.setdefault(post, []).append(room)
    out = []
    for who, d in sorted(people.items()):
        for post in listed(d.get('posts')):
            if post in held_by and who not in held_by[post]:
                out.append((who, post, sorted(declared_in[post]),
                            sorted(x for x in held_by[post] if x) or ['nobody']))
    return out


def unrouted(rooms):
    """(open tickets owned by a post nobody holds, tickets that could not be read).

    An absent owner is read by the agenda as a BUSY one, so a ticket owned by nobody does not
    merely sit there. It stands at the head of a queue that never advances, and everything
    behind it is invisible. Two tickets were once in exactly that state, owned by a post whose
    only room was deliberately unoccupied.

    A post is HELD when a live room declares it and somebody occupies that room. Both halves are
    facts on disk. Which post a ticket SHOULD belong to is a decision and stays with a being."""
    held = set()
    for d in rooms.values():
        if d.get('status') == 'live' and d.get('occupant'):
            held.update(listed(d.get('post')))
    out, bad = [], []
    for path in sorted(glob.glob(TICKETS)):
        rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
        try:
            t = json.load(io.open(path, encoding='utf-8'))
        except Exception as e:
            bad.append((rel, str(e).split('\n')[0]))
            continue
        if not isinstance(t, dict):
            bad.append((rel, 'not a JSON object'))
            continue
        if t.get('state') == 'open' and str(t.get('owner') or '').strip() not in held:
            out.append((t.get('id') or os.path.basename(path), str(t.get('owner') or ''),
                        str(t.get('title') or '')))
    return out, bad


def main():
    repo.console()
    rooms, bad_rooms = cards('workspaces/*/workspace.yaml')
    people, bad_people = cards('personas/*/persona.yaml')
    if not rooms and not bad_rooms:
        # No rooms at all is not a clean bill. It means this looked at nothing.
        print('NOT ESTABLISHED: no workspaces/*/workspace.yaml found, so nothing was compared.')
        return 2
    tickets, bad_tickets = unrouted(rooms)
    found = {
        'unreadable': bad_rooms + bad_people + bad_tickets,
        'no persona': no_persona(rooms, people),
        'empty': empty_live(rooms),
        'collisions': collisions(rooms),
        'posts': post_conflicts(rooms, people),
        'tickets': tickets,
    }

    print('rooms: %d, personas: %d' % (len(rooms), len(people)))
    print('cards or tickets that do not parse: %d' % len(found['unreadable']))
    for rel, why in found['unreadable']:
        print('  %-44s %s' % (rel, why[:70]))
    print('rooms whose occupant is not an existing persona: %d' % len(found['no persona']))
    for room, who in found['no persona']:
        print('  %-24s occupant %s has no personas/%s/persona.yaml' % (room, who, who))
    print('live rooms with no occupant and no `unoccupied:` reason: %d' % len(found['empty']))
    for room in found['empty']:
        print('  ' + room)
    print('session names claimed by more than one room: %d' % len(found['collisions']))
    for name, owners in found['collisions']:
        print('  %-24s %s' % (name, ', '.join(owners)))
    print('posts a card claims while the declaring room names somebody else: %d'
          % len(found['posts']))
    for who, post, where, occupants in found['posts']:
        print('  %-12s claims %-28s room %s names %s'
              % (who, post, ', '.join(where), ', '.join(occupants)))
    print('open tickets owned by a post nobody holds: %d' % len(found['tickets']))
    for tid, owner, title in found['tickets']:
        print('  %-12s %-28s %s' % (tid, owner[:28], title[:40]))
    return 1 if any(found.values()) else 0


if __name__ == '__main__':
    sys.exit(main())
