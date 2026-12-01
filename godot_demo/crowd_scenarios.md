# Local civilians and the graph executor

Neither module calls a language model. The application may pass a preferred, already
validated movement channel; legality, visible cues and every physical step remain local.

| Scenario | What the player can see or use |
|---|---|
| `record` | People near the panel watch or step aside. A nearby runner gets room without clearing another street. |
| `witness` | A local observer turns toward the cue, approaches a visible position and holds a readable offer to confirm it. The affirmation expires; without a witness, the mission still works. |
| `relay` | A messenger holds after seeing the signal, offers the mark to one visible nearby resident, and briefly waits for their acknowledgement. Busy or unavailable neighbours do not receive it. |
| `capture` | Residents near the tag or checkpoint can look, listen, or make room. They do not catch the player. |
| `trail` | Residents can notice the local pickup or imprint. They do not know which station the player will use next. |

`actors.crowd_event(scenario, event, origin_world, requested = "")` returns the number
of individuals who noticed a local cue. Valid events: `entered`, `clue`, `panel`,
`bypass`, `sprinting`, `signal`, `near_crowd`, `ant_present`, `tagged`, `checkpoint`,
`imprint` (only where mapped for the selected scenario). `flow`, `pause`, `part`,
`cluster`, `disperse` can guide a choice among the legal behaviours; they never
broadcast an action beyond sight. `entered` itself leaves errands alone. Closed
walls block all perceptions; nearby sounds allow a turn without requiring
the person to have looked the right way beforehand.

The per-person lifecycle is routine → noticed → choose → physical movement → hold
→ recovery → routine. An offer branches from hold, requires a recipient under
2.95 m away and rechecks line of sight at acceptance; it cannot propagate through
the whole crowd. `crowd_status()` returns bounded local trace; `civic_signal` emits
a phase change dictionary. `crowd_fact(origin_world)` demands physical locality
and sight to a recently held witness mark. It is an optional bonus, not proof
that the player completed a mission interaction.

`actors.plan_ant(motion_id, goal_world)` switches to a graph path and returns false
if it cannot plan a reachable destination. `ant_arrived(goal, radius = 1.3)` checks
actual distance, grade and unobstructed proximity. Use that to start a timed job,
not a successful route computation. Identical plans don't restart navigation.
Legacy `set_strategy` cannot erase an explicit plan. Call `reset(profile)` only
when starting a round: cold starts near the dispatcher, proof at the workshop
center, and irony at the market. Spawn never completes a task.
Sight and last observed position remain separate from destination assignment.

Race motions in metres/sec: collect 4.25, present 4.35, verify 4.15, appeal 3.85,
file 4.65, dispatch 4.75. These are below the player's 4.85 m/s. Animation
reads actual CharacterBody velocity.
Neither civilians nor B teleport after spawning.

Offline test (Godot 4.6.1):
```text
--headless --fixed-fps 120 --path <godot_demo> --script res://tests/verify_civic_scenarios.gd
```
Append `-- --civic-report=<absolute writable file>` to export measured JSON.

### Relay: conditional acceptance on the frozen district

For seed **1703**, the test instantiates the real station props and collision, then
lets the stock schedules run. No residents are added or repositioned after
round start. Each probe applies one offline `relay/signal` cue at an actual
workshop (`cabinet`) or dispatcher (`exit`) interaction point. This does not
simulate a full antagonist race.

| Actual station and cue after start | Preference | Residents alerted | Physical offer → acknowledgement |
|---|---|---:|---|
| Workshop, 0.30 s | Default | 1 | None. One resident shows «У меня отметка» for 124 physics ticks; there is no offer or acknowledgement label. |
| Workshop, 20.00 s | Default | 1 | None. The former positive fixture no longer provides a pair on this graph. |
| Workshop, 78.00 s | Default | 2 | Resident 6 → 0: one offer at +1.53 s and one acknowledgement at +1.78 s. |
| Dispatcher, 12.00 s | `pause` | 2 | None. The cue reaches both, but this timing does not result in a handoff. |
| Dispatcher, 18.00 s | Default | 2 | None. Resident 7 holds the mark; resident 3 chooses to make room rather than listen. |
| Dispatcher, 18.00 s | `pause` | 2 | Resident 7 → 3: one offer at +1.95 s and one acknowledgement at +2.60 s. |
| Dispatcher, 82.00 s | Default | 2 | Resident 3 → 7: one offer at +1.43 s and one acknowledgement at +2.08 s. |

In the default workshop replay the two residents were **2.21 m** apart before
the cue. Physical distance was **2.37 m at the offer / 2.55 m at the
acknowledgement**. At the default dispatcher window the corresponding distances
were **1.24 m / 0.64 m** (the implementation's limit is 2.95 m). In the earlier
18 s dispatcher comparison, the residents were already in line of sight **0.94 m**
apart. The allowed `pause` preference makes resident 3 listen; it does not
create the pair or complete the transfer.

Both residents were on the street grade with clear line of sight at each offer
and acknowledgement. The test checks actual participants' feet, motion, and
both world labels «Отметка передана» / «Принято». Neither «У меня отметка» nor
«Передаю отметку» counts as a receipt.

Add `--civic-relay-census` after Godot's `--` for **92 observations** across
both sites (at 0.30 s and every two seconds from 2 to 90 s) and the two
dispatcher comparisons and neighbouring attempts. For just a discovery pass use `--civic-relay-discover`,
or replay specific stock schedules with e.g.
`--civic-relay-probe=cabinet:78,exit:82,exit:18,exit:18:pause`. Candidate hints are
projections only; every claimed handoff was replayed natively. These checks
establish a conditional mechanic, not a frequency estimate or tournament data.
