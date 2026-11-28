# Session logging: ethics in two tiers

Version 2, 28 November 2026. The owner decided that session logging starts with internal use, and that
the full ethics process is bolted on before any research whose results are made public.

| Tier | When | Wording | State |
| --- | --- | --- | --- |
| **Internal** | Sessions run to test models and the tool, with the team and its partners. Nothing is published or used as research data. | `src/mekhane/ethics/internal-v1.json` (below) | In use now, and the default |
| **Research** | Workshops whose results may be published, quoted, or used as research data | `src/mekhane/ethics/research-v1.json` (parts 1 to 3 below) | Not switched on. Bolt on the process in "Switching on research use" first |

Both tiers record consent in the same way (part 3): each role sees the wording, its grant or withdrawal
is saved with the wording's fingerprint, and a recording whose consent does not cover its log is
refused. A recording states its purpose in its workshop details, and its consent must use the wording
for that purpose.

Recordings made under the internal tier stay internal. To use them for research later, ask again under
the research tier; the internal wording tells participants so.

## Internal use (in effect)

### What the organiser does

1. Before the session, choose neutral role names and a deletion date for recordings, for example six
   months on.
2. Switch on logging, fill in the session details (title, organiser, contact, deletion date), and let
   each role read and answer the wording below.
3. Keep recording files on the team's own storage, and delete them by the date given. Share links only
   when every logged role agreed to sharing; the editor leaves the log out otherwise.

No ethics committee or approval reference is needed for internal sessions, because nothing from them is
published or used as research data. If that changes, the research tier applies.

### Internal wording, as participants see it

**Recording your actions in this internal session**

This is an internal session, "[session title]", run by [organiser] ([contact]) to test simulation models
and the mekhane tool. We would like to record the choices made in the simulation so that the team can
replay the session and improve the models.

**What we record:** each choice made under your role name, such as a click, a value you set or a change
to a setting, together with the time and the simulation step. We do not record names, voices, faces or
anything else.

**Your choice:** taking part does not depend on this. If you say no, you still play and your choices are
simply not recorded. You can stop the recording for your role at any time, and your role's recorded
choices are then deleted straight away.

**Who sees it:** the team working on mekhane and our partners in this work, for the purpose above. It is
not published and not used for research. If we later want to use it for research, we will ask you again
under a separate process.

**How long:** we delete the recording by [deletion date].

Please choose a role name that does not identify you, such as "Hub A".

1. *(Required)* I agree that the choices made under this role name in this session are recorded, with
   the time and the simulation step.
2. *(Required)* I agree that the team may replay and study the recording to test and improve the models
   and the tool.
3. *(Optional)* I agree that the recording, including this role name, may be shared by link with the
   wider team and our partners in this work. I understand a shared link cannot be recalled.

**For a team:** everyone acting under this role name has read this and agrees.

## Switching on research use

Do all of these before the first research workshop:

1. Settle every `[CONFIRM]` in parts 1 and 2 with the institution's ethics committee and data protection
   officer: lawful basis, data controller, retention, withdrawal deadline, where files are kept.
2. Obtain the ethics approval reference. The editor asks for it, and a research recording without one is
   refused.
3. If the committee changes the wording, add `research-v2.json` rather than editing `research-v1.json`,
   and update part 2 to match.
4. Switch on research mode where the service runs: `MEKHANE_RESEARCH_MODE=on`. Until then the service
   does not offer the research wording, and the editor offers only internal sessions.

The remaining parts describe the research tier.

## Part 1. Ethics note (research tier)

### Purpose

mekhane runs simulations of shared resources, such as a reuse hub's stock or a token economy. In a
workshop, small groups take roles and make choices at each step, such as releasing materials, setting
a price or approving a transfer. The session log records those choices so that the session can be
replayed and studied: how groups decided, where a commons came under strain, and which rules changed
behaviour.

### What is recorded

For each action taken while logging is on:

- the time, from the facilitator's browser;
- the role name under which it was taken, chosen by the participants (for example "Hub A");
- the simulation step it applied to;
- what was done: a click on a node, a value set, a parameter changed, or a run control (step, play,
  pause, reset).

For each role, the tool also records a consent event: the time, the role name, which statements were
agreed, and a fingerprint (SHA-256) of the exact wording shown.

### What is not recorded

Names, email addresses, faces, voices, screens, keystrokes outside the simulation, or anything typed into
free-text fields other than the role name. Videos exported by the tool show the model's diagram and charts
only, never role names or the session log.

### Pseudonymity and re-identification

Role names are pseudonyms. In a small workshop, a role name together with the time and the room can
still identify a person or a team. Facilitators should therefore suggest neutral role names, such as
"Hub A" or "Inspector 2", and discourage real names or job titles. The data is treated as personal data
for as long as anyone can link a role to a person [CONFIRM with the data protection officer].

### Voluntariness

Taking part in the simulation never depends on agreeing to the log. A group that does not agree still
plays: its actions are simply not logged. Facilitators must say this aloud before asking for consent.
Where the facilitator is the participants' employer, manager or assessor, an independent person should
ask for consent [CONFIRM for each workshop].

### Teams

When several people act under one role, every one of them must agree, and the facilitator confirms this
in the tool. If any of them declines, that role is not logged.

### Lawful basis and approval

[CONFIRM] The lawful basis for processing, for example consent or a public task for university research
under UK GDPR. Also: the data controller (Adventurous Systems Ltd, or the university running the
workshop), and the ethics approval reference, which is recorded with the workshop details.

### Storage, sharing and retention

- Nothing is stored on a mekhane server. The log exists in the facilitator's browser, in recording files
  the facilitator saves, in the browser's local library on that device, and in share links.
- A share link carries the whole recording inside the link. Anyone who receives the link can open it,
  and a link cannot be recalled once sent. The tool therefore leaves the session log out of share links
  unless every logged role agreed to wider sharing.
- Recording files are kept by the research team, on encrypted storage that the organiser controls
  [CONFIRM where].
- Session logs are deleted [CONFIRM: for example 12 months] after the workshop, or once the analysis is
  complete, whichever is sooner. Anonymised summaries, in which no role can be linked to a person, may
  be kept.

### Withdrawal

- During the workshop: a role can withdraw at any time. The tool deletes that role's logged actions at
  once and keeps a record that consent was withdrawn, with no actions attached.
- After the workshop: participants may ask the organiser to delete their role's entries until
  [CONFIRM: a date, for example 4 weeks after the workshop]. After that date, the data may already be
  part of anonymised results that cannot be separated.
- Anything already shared with consent, or published, cannot be recalled.

### Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Pressure to agree in a group setting | Consent is per role; declining never stops a group playing; an independent person asks where there is a power relationship |
| A role name identifies a person | Neutral role names; data treated as personal while linkable; summaries only in publications |
| A share link spreads further than intended | Session log left out of links unless every role agreed to sharing; links named as unrecallable in the wording |
| Wording changes after consent was given | Each consent event stores the fingerprint of the exact wording shown; a new wording is a new version |
| Logging continues after someone leaves | Logging can be paused, and a role can be withdrawn at any time; the tool shows plainly when it is logging and for which role |

### Responsibilities

- **Organiser:** fills in the workshop details (title, organiser, contact, approval reference) and settles
  every `[CONFIRM]` above.
- **Facilitator:** reads out the information, asks for consent for each role, and confirms team
  agreement in the tool.
- **Research team:** keeps the files securely and deletes them on time.

## Part 2. Participant-facing wording (research tier)

This is the text the editor shows each role before its actions are logged. Square-bracketed fields are
filled in from the workshop details.

### Recording your actions in this session

This workshop, "[workshop title]", is run by [organiser] ([contact]). We would like to record the
choices your group makes in the simulation so that we can replay the session afterwards and learn how
groups make decisions about shared resources.

**What we record:** each choice made under your role name, such as a click, a value you set or a change
to a setting, together with the time and the simulation step. We do not record names, voices, faces or
anything else.

**Your choice:** taking part in the simulation does not depend on this. If you say no, you still play
and your choices are simply not recorded. You can stop the recording for your role at any time during
the workshop, and your role's recorded choices are then deleted straight away. After the workshop you
can ask [contact] to delete them until [withdrawal deadline].

**Who sees it:** the workshop team, for the purpose above. We will share it more widely, or quote from
it, only if you agree below. A shared link cannot be recalled once sent.

**How long:** we delete the recording by [retention date]. Results we publish will not identify you.

Please choose a role name that does not identify you, such as "Hub A".

**Statements:**

1. *(Required)* I agree that the choices made under this role name in this session are recorded, with
   the time and the simulation step.
2. *(Required)* I agree that the workshop team may replay and study the recording for the purpose
   described above.
3. *(Optional)* I agree that the recording, including this role name, may be shared beyond the workshop
   team, for example by link with other researchers. I understand a shared link cannot be recalled.
4. *(Optional)* I agree that short anonymised descriptions or excerpts of what this role did may be
   quoted in reports, teaching and publications.

**For a team:** everyone acting under this role name has read this and agrees.

Buttons: **Agree and start recording** (enabled once statements 1 and 2 are ticked, and the team box
where it applies), **Do not record this role**.

## Part 3. How consent is recorded (both tiers)

- **The text:** `src/mekhane/ethics/internal-v1.json` and `research-v1.json` hold the wordings as data.
  A wording's fingerprint, the SHA-256 of its canonical JSON, identifies it. The service serves them at
  `GET /api/consent?purpose=internal` and, in research mode only, `?purpose=research`. Changing a
  wording means adding a new version file; older versions stay, so older recordings still verify.
- **Workshop details:** purpose (`internal` or `research`), title, organiser, contact, approval
  reference (required for research), withdrawal deadline and retention date, entered by the facilitator
  and saved in the recording.
- **Consent events, saved in the recording:**

  ```json
  {"at": "2026-11-28T14:00:05.120Z", "role": "Hub A", "event": "grant",
   "text_hash": "<fingerprint of the wording shown>", "items": ["log", "replay", "share"], "team": true}
  {"at": "2026-11-28T15:10:44.002Z", "role": "Hub A", "event": "withdraw",
   "text_hash": "<same fingerprint>", "items": []}
  ```

  The items are `log` and `replay` (both required), `share` (optional), and in the research tier
  `quote` (optional).
- **Rules the editor applies:**
  - an action is logged only if its role's latest consent event is a grant of `log` and `replay`;
  - withdrawing deletes that role's logged actions;
  - a share link includes the session log, consent events and workshop details only if every logged
    role granted `share`; otherwise the link carries the model run alone, and the editor says so.
- **What `verify` checks:** the hash over the workshop details and consent events (tampering), and that
  every logged action has a grant of `log` and `replay` before it, under a known wording for the
  session's purpose, with no withdrawal in between, and that a research session carries an approval
  reference (compliance). It reports any problems in plain sentences.
