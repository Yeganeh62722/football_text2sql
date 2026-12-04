# Football DB — Semantic Model

**Iran Persian Gulf Pro League, season 2026-27 (1405-06)**
Source: varzesh3.com public API, snapshot taken 2026-11-01 (after matchweek 11).
Engine: SQLite. Open it **read-only** (`file:football.db?mode=ro`).

| | |
|---|---|
| Teams | 18 |
| Matches | 306 (34 matchweeks × 9) — 95 finished, 1 awarded, 3 cancelled, 207 scheduled |
| Players | 531 (names in Persian) |
| Lineup rows | 3,945 (starters + bench) |
| Goals / Cards / Subs / Penalties / VAR | 187 / 327 / 855 / 21 / 39 |

---

## Football language → tables

| Fan / analyst says… | Table · column |
|---|---|
| competition, league | `competition` |
| season | `season` (`name` = '2026-27', `name_jalali` = '1405-06') |
| club, team, side | `team` (`name` English, `name_fa` Persian, `city`) |
| fixture, game, match, result, score | `match` |
| matchweek, round, هفته | `match.round` (1–34) |
| home / away, host / guest, میزبان / میهمان | `match.home_team_id` / `match.away_team_id` |
| final score | `match.home_goals`, `match.away_goals` |
| win / draw / loss | `match.result` ('H','D','A') or `v_team_match.outcome` ('W','D','L') |
| referee, داور | `referee` via `match.referee_id` |
| stadium, venue, ورزشگاه | `stadium` via `match.stadium_id` |
| formation, آرایش | `match.home_formation` / `match.away_formation` |
| manager, head coach, سرمربی | `coach` via `match_coach` (per match, per team) |
| lineup, starting XI, bench, ترکیب | `lineup` (`is_starter` 1/0) |
| position | `lineup.position` ('GK','DF','MF','FW'), starters only |
| goal, scorer, گل | `goal` |
| own goal, گل به خودی | `goal.is_own_goal = 1` |
| penalty, پنالتی | `penalty` (all attempts); converted ones also in `goal` with `is_penalty = 1` |
| yellow / red card, sending-off | `card.card_type` ('yellow','second_yellow','red') |
| substitution, تعویض | `substitution` (`player_in_id`, `player_out_id`) |
| VAR | `var_decision` |
| league table, standings, جدول | view `v_standings` |
| minutes played | view `v_player_minutes` (approximate) |

## Tables

### `match`
| column | meaning |
|---|---|
| `match_id` | PK |
| `round` | matchweek number |
| `status` | `finished`, `awarded` (forfeit, 3-0 by disciplinary decision), `cancelled`, `scheduled` |
| `kickoff_utc` | ISO UTC; NULL for unscheduled fixtures |
| `match_date`, `kickoff_local` | Tehran local date/time (UTC+03:30) |
| `match_date_jalali` | Persian calendar date as published, e.g. `1405/06/11` |
| `home_team_id`, `away_team_id` | FK → `team` |
| `home_goals`, `away_goals`, `result` | only set when `status IN ('finished','awarded')` |
| `referee_id`, `stadium_id` | FK; may be NULL for future fixtures |
| `home_formation`, `away_formation` | e.g. `4-2-3-1`; finished matches only |

### `lineup` — PK (`match_id`, `player_id`)
`team_id`, `shirt_number`, `is_starter`, `formation_line` (0 = GK … highest = attack), `position` (derived: line 0 GK, line 1 DF, highest line FW, rest MF; NULL on bench).

### `goal`
| column | meaning |
|---|---|
| `team_id` | team **credited** with the goal (the one whose score went up) |
| `player_id` | scorer |
| `scorer_team_id` | team the scorer plays for — **differs from `team_id` for own goals** |
| `minute`, `added_time` | `90+6` → `minute = 90, added_time = 6` |
| `half` | `first_half` / `second_half` |
| `is_own_goal`, `is_penalty` | 0/1 |

Invariant: for every finished match, `COUNT(goal)` per `team_id` equals `home_goals` / `away_goals`.

### `card`, `substitution`, `penalty`, `var_decision`
All have `match_id`, `team_id`, `minute`, `added_time`, `half` (`card.half` can also be `after_full_time`).
- `penalty.outcome`: `scored`, `saved`, `missed`
- `var_decision.decision`: `goal_disallowed`, `penalty_awarded`, `penalty_cancelled`, `card_changed`. `team_id` is the side the event was recorded under; `player_id` may belong to the other team.

### `match_coach` — PK (`match_id`, `team_id`)
Coach on the touchline for that team in that match. Several teams changed coach mid-season.

### Lookup tables
`competition`, `season`, `team`, `player`, `coach`, `referee`, `stadium` — id + name.

## Views
| view | grain | notes |
|---|---|---|
| `v_team_match` | one row per team per counted match | `venue` home/away, `goals_for`, `goals_against`, `outcome` W/D/L. Includes the awarded match. |
| `v_standings` | one row per team | played, won, drawn, lost, GF, GA, GD, points. Order with `points DESC, goal_diff DESC, goals_for DESC`. |
| `v_match` | one row per match | team and referee names already joined |
| `v_player_minutes` | player × finished match | regulation minutes only; stoppage time ignored |


## Metric definitions and reporting conventions

Use these definitions to translate ordinary fan language into measurable database
questions. They are semantic guidance, not prewritten answers or fixed SQL statements.

| Fan wording / metric | Correct interpretation and relationships | Reporting convention |
|---|---|---|
| league leader / صدرنشین | Use `v_standings`; the relevant fields are `team`, `played`, `points`, and `goal_diff`. | Rank by `points DESC`, then `goal_diff DESC`, then `goals_for DESC`; return the leader. |
| top scorers / گلزنان برتر | Count rows in `goal` per scorer; exclude `is_own_goal = 1`. A player's club comes from `scorer_team_id`, not the credited-goal `team_id`. | Respect an explicit N; otherwise show a short top-five leaderboard. Break ties by player name. |
| red cards / اخراج | Count both `card_type = 'red'` and `card_type = 'second_yellow'`, grouped by `card.team_id`. | For a team red-card comparison, list all teams with at least one sending-off, ordered by count DESC and team name. |
| yellow cards by referee / کارت زرد داور | Connect `card` to `match` through `match_id`, then `match.referee_id` to `referee`. Count only `card_type = 'yellow'`. | Show the top three referees, ordered by count DESC and referee name. |
| best home record / بهترین میزبان | Use `v_team_match` with `venue = 'home'`; compute points from `outcome` (win = 3, draw = 1, loss = 0). | Show the top three teams, ordered by home points DESC and team name. |
| goalkeeper clean sheets / کلین‌شیت | Count a clean sheet when a goalkeeper is in `lineup` as `position = 'GK'` and `is_starter = 1`, their team conceded zero (`v_team_match.goals_against = 0`), and the match is `finished`. Join `v_team_match` to `lineup` on BOTH `match_id` and `team_id`. | Show the top five goalkeepers, ordered by clean sheets DESC and goalkeeper name. |
| late goals / گل‌های دقایق پایانی | A goal after minute 75 is in `second_half` with `minute >= 76`. For the team credited with scoring, group by `goal.team_id`. | Show the top three teams, ordered by late-goal count DESC and team name. |
| coach's different formations / آرایش‌های متفاوت سرمربی | Join `match_coach` to `match`; choose `home_formation` when `match_coach.team_id = match.home_team_id`, otherwise choose `away_formation`. Count distinct non-NULL formations per coach and team; use finished matches. | Always show the top three coach/team pairs, ordered by distinct formations DESC and coach name, even if the visitor phrases the question in singular form. |
| player minutes / دقایق بازی | Sum `v_player_minutes.minutes_played` per player and team. This view is approximate and covers regulation time. | Show the top five players, ordered by total minutes DESC and player name. |
| changed head coach / تغییر سرمربی | `match_coach` records one coach per team per match. First identify changed teams by grouping `match_coach` at team grain (`GROUP BY team_id`) and retaining teams with more than one distinct `coach_id`. Separately aggregate each `(team_id, coach_id)` stint for first round, last round, and number of matches. Never apply the distinct-coach threshold to a group that already includes `coach_id`. | List teams and their coaches in team-name and first-round order; this is a history, not a leaderboard. |
| VAR decisions by kind / انواع تصمیم VAR | Count rows in `var_decision` grouped by `decision`. | Return every decision kind and its count. This is a distribution, not a ranking; row order is immaterial. |
| a match between two named teams | Resolve both teams through `team`, match them against home/away in either direction, and require `match.status = 'finished'` when asking for a played result. | Return round, date, home-team name, away-team name, and the home/away score in that order. Always group the home/away alternatives in parentheses before applying other filters. |

A metric named in the question is not ambiguous merely because the visitor says
"best", "most", or "top". Ask for clarification only when the question supplies no
usable criterion (for example, "Who is the best player?" with no goals, minutes,
clean-sheet, or other measure). These reporting conventions define useful defaults
for the application; they do not authorize inventing values or querying outside this
SQLite database.

## Output contracts (mandatory visible result shape)

The SQL generator must treat these as presentation contracts, not optional suggestions:

- Team comparisons return the English `team.name` plus the requested metric/count; never `team_id` unless the visitor explicitly asks for IDs.
- Person names use `name_fa` for players, coaches, and referees; team names use English `team.name` in result sets.
- Top scorers: `player, team, goals`; top five.
- Red-card teams: `team, reds`; all teams with at least one sending-off.
- Yellow-card referees: `referee, yellows`; top three.
- Best home record: `team, home_points`; top three.
- Own goals: `match_id, scorer, scorer_team, benefited_team, minute, added_time`; ordered by `match_id`.
- Changed coaches: `team, coach, first_round, last_round, matches`; one row per team/coach stint.
- Clean sheets: `goalkeeper, team, clean_sheets`; top five.
- Late goals: `team, late_goals`; top three.
- Formation variety: `coach, team, formations`; top three.
- Player minutes: `player, team, minutes`; top five.
- VAR decision distribution: `decision, n`; every decision kind, ordered by count descending.
- A named-team match result: `round, match_date, home, away, home_goals, away_goals`.

These contracts define only what to return and how to interpret the football language. They do not contain fixed answers or evaluation rows.

## Important grain and name-resolution clarifications

- A visible club label is a name, not a key. Resolve Persian club mentions against `team.name_fa` or the
  authoritative English/Persian team-name lookup supplied at request time. For result display, use `team.name`.
  Never compare Persian text with `team.name`, and never alias a numeric `team_id` as though it were a team name.
- An own-goal scorer is still a player. The player name comes from `player.name_fa` through
  `goal.player_id`; the scorer's club comes from `goal.scorer_team_id`; the club credited with the goal
  comes from `goal.team_id`. Do not substitute either club name for the player's name.
- Coach history uses two grains and two separate aggregations. First identify changed teams by grouping
  `match_coach` by `team_id` ONLY and applying `COUNT(DISTINCT coach_id) > 1`. Separately aggregate records
  by `(team_id, coach_id)` after joining `match` on `match.match_id = match_coach.match_id`; first round is
  `MIN(match.round)`, last round is `MAX(match.round)`, and match count is `COUNT(*)`. `match_id` is an opaque
  fixture identifier, never a round number. Retain only stints whose team is in the changed-team set. Never
  apply `HAVING COUNT(DISTINCT coach_id) > 1` to a `(team_id, coach_id)` group: its distinct coach count can
  only be one. Do not join a team-level summary back to raw `match_coach` records.
- `v_player_minutes` already contains the player and team identifiers for each player-match row. Join it
  directly to `player` and `team`; do not join `lineup` again, because that expands each player-match row
  to all players in that team's lineup and inflates summed minutes.
- `goal.team_id` identifies the team whose score was credited. For a late-goal team leaderboard, join that
  key to `team.team_id` and display `team.name`; never display the numeric key.
- Formation comparisons are per `(coach_id, team_id)`, but the visible result must contain the coach's
  Persian name and the team's English name, not either identifier. Rank the top three pairs.

## Join rules (the usual mistakes)
1. A team appears in a match as **either** home or away. Use `v_team_match`, or `OR`, or `UNION ALL` — never only `home_team_id`.
2. Scorer's club = `goal.scorer_team_id`, not `goal.team_id`. Exclude `is_own_goal = 1` for scorer charts.
3. Do not add `penalty` rows to `goal` rows; converted penalties are already in `goal`.
4. Join `v_team_match` to `lineup` on **both** `match_id` and `team_id`.
5. Referee and stadium live on `match`, not on event tables.
6. Played matches = `status = 'finished'`. The standings also count `awarded`.
7. A sending-off is `card_type IN ('red','second_yellow')`.

## Known data quirks
- Player and coach names are Persian only; team names exist in both English and Persian.
- 58 substitutes entered the pitch without being listed on the bench (source gap); they appear in `substitution` but not in `lineup`.
- One player id (288406) has no name in the source and is stored as `(نامشخص)`.
- Stadium names are as published; some are short forms (e.g. `تختی`).
- Rounds are not strictly chronological: postponed games keep their original round number.
