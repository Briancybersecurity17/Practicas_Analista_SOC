# SOC Training Simulator (L1 → L2)

**Español** · **English**

This is a simulator for practicing the job of a security analyst
(SOC): you receive alerts, investigate by writing real SIEM queries (KQL
or SPL), decide whether to contain or escalate, and you are graded
against an explicit L2 rubric.

**It is not a course or a quiz. It is practice with consequences:** if you
fall short on scope, the case is not really closed.

Words that will show up a lot, in case you are starting from zero:

- **SOC** = the security team that watches alerts 24/7. You are the
  analyst on that team.
- **SIEM** = the system where all the company's logs come together and
  where you ask questions with queries. KQL is the language of
  Microsoft Sentinel/Defender; SPL is Splunk's. You pick whichever you
  want and can switch later.
- **Level L1 and L2** = the two levels of rigor. **L1** is basic:
  *"is this malicious?"*. **L2** is the real one: *"what is the scope of
  this attack and how do I close it?"* — that requires pivoting,
  correlating and deciding.

---

## How to play

**Everything is played from the app.** The app runs in your PC's
browser and also on your phone, installed like any other app. There you
read alerts, write queries, answer, get graded: all with taps and
keyboard.

**The terminal is only needed for one thing: starting the app.** After
that you don't need it to play. (If you care about the code, almost
every tool also has a terminal version, but you don't need them to
play.)

### Install on PC (once)

Designed for Windows; on Linux or Mac the steps are the same with your
system's terminal.

1. **Install Python 3** from [python.org/downloads](https://www.python.org/downloads/).
   In the Windows installer check **«Add python.exe to PATH»** before
   clicking *Install*: without that, the terminal can't find `python`.
2. **Install Git** from [git-scm.com](https://git-scm.com/downloads)
   (the default options are fine). Git downloads the project and later
   lets the app update itself.
3. **Open a terminal** in the folder where you want to save the project
   (for example, Documents): in File Explorer, go into that folder,
   click the address bar, type `cmd` and press Enter. A black window
   opens already standing in that folder.
4. **Download the project and enter its folder**, one command at a time
   (copy, right-click to paste and press Enter):

   ```bash
   git clone https://github.com/Briancybersecurity17/Practicas_Analista_SOC.git
   ```

   ```bash
   cd Practicas_Analista_SOC
   ```

5. **Install the only dependency:**

   ```bash
   pip install pyyaml
   ```

6. **Start the app:**

   ```bash
   python console/server.py
   ```

   When `http://127.0.0.1:8099` appears, open that address in your
   browser and **that's where you play**: everything else is done with
   clicks inside the app. Keep the black window open while you play:
   it is the engine of the app, if you close it the app shuts down. To
   shut it down, `Ctrl+C` in that window.

**Next times:** open a terminal inside the
`Practicas_Analista_SOC` folder (step 3), repeat only step 6 and done.

> Did you download the project with the green **Code → Download ZIP**
> button instead of Git? That works too (unzip it and continue from
> step 3, inside the unzipped folder), but that copy **does not update
> from the app**: to get the new version you have to download it again.

### On your phone

The app also runs on a phone or tablet (Termux + Chrome, no
internet), installed like any other app and in full screen: a step by
step guide, written for someone who never used a terminal, in
[ANDROID.en.md](ANDROID.en.md).

**Updating:** when you open the app, if there is a new version it tells
you and you update with one tap on «Update», without opening the
terminal (with `git pull` in the project folder it also works).

### Do I need API keys or internet?

**No.** The simulator starts and plays fully without internet, without
accounts and without paying anything: everything is local files.

The **only** thing that uses API keys is optional: the **AI Teacher**
(see below). If you don't use it, you don't need any key.

---

## Why it exists

Nowadays there are plenty of resources to learn to attack and few to
practice defense. And setting up a real Blue Team lab (SIEM, endpoints,
an organization with alerts) is usually expensive, and for many people
plainly out of reach.

I started this project to train myself and get my first shot as a SOC
analyst. Along the way it became something that can also help others:

- whoever already studied cybersecurity and needs to **practice the
  defensive side** with cases that look like real work;
- whoever wants to **get into a SOC** and needs to learn KQL or SPL by
  investigating, not just reading;
- and whoever **starts from scratch**: the training path begins with the
  basics and the app gives you the full query explained until you no
  longer need it. With honesty though: **this does not replace an
  introductory networking course**. If you never touched networks, it is
  better to first take the Cisco NetAcad one *(junior cybersecurity
  analyst path)*, which explains the basics well — what an IP is, a
  port, how a packet travels — things not taught here: the project
  starts right at the analysis.

It costs practically nothing: it runs on a modest laptop or on a phone,
without internet, without accounts and without paying for any service.
The idea is to lend a hand to everyone equally.

---

## What's inside the app

The main menu has this:

| In the menu | What it is |
|---|---|
| **01 · Training** | Start from scratch: what a query is, how to filter, how to pivot. 40 exercises with help that fades as you learn. |
| **02 · Analyze alerts** | The cases: a real (fictional) incident with telemetry, to investigate and close with a report. |
| **03 · Learn to detect attacks** | Cards of real attacks with guided practice, to build detection judgment. |
| **04 · ACME Organization** | The whole company with no particular case: devices, logs, intel and mail, to play with the tools. |
| **06 · Technical interview** | A mock run: alert on screen, you answer without editing and it grades how you communicated it. |
| **05 · Options** | Your progress, transferring it between PC and phone, and the teacher's API keys. |
| **Teacher** (top right) | A chat with an AI teacher who knows the material and does not give grades. |

And inside each case you have the tabs **Case · Investigate · Action
matrix · Rule · Report**.

---

## The 6 playable cases

There are **six complete scenarios**, from SC-001 to SC-006. Each one
starts with an alert in your queue and ends with a closed report.

**They are based on real events:** each one was modeled on incident
reports published by real researchers (The DFIR Report, SensePost,
Unit 42 of Palo Alto, Microsoft, MITRE ATT&CK — the public catalog of
attack techniques). The exact sources are not cited here so as not to
spoil the answer for you.

And in plain words, what each one is about:

| Case | What it is about |
|---|---|
| **SC-001 — Office macro to C2** | Someone opens a Word file and from there the attacker takes control of the machine (C2 = the server they issue commands from). |
| **SC-002 — Web shell on Linux** | A web server is left with a backdoor hidden in a file. |
| **SC-003 — Kerberoasting** | An attacker steals passwords from Kerberos (Windows' credential system) by requesting tickets in bulk. |
| **SC-004 — AiTM → BEC on Microsoft 365** | They steal your mail session (AiTM = the attacker sits in the middle of the login) and then use your account to scam the company. |
| **SC-005 — Targeted spyware** | Spyware aimed at a particular person or company. |
| **SC-006 — SSRF → ransomware** | A hole in a web app lets the attacker inside the internal network, and that ends in ransomware encryption. |

There are **35 alerts in total** and 6 of them are complete cases (the
ones above) and 29 are monitoring ones to practice.

The first one:

**SC-001 — Office macro to C2.** It has **1628 events**, and almost all
of them are normal company activity: only a small part is the malice.
That is the point — you won't find anything by glancing.

What makes it training and not a quiz:

- **The decoys look like the attack.** A lot of the legitimate activity
  looks the same as the malicious one at first sight: to decide you
  have to look at more than one piece of data, not just one.
- **The data looks like the real thing**, with the irregularity of
  reality: there are no textbook patterns you can read at a glance.
- **The real scope is not always in the alert.** Whoever contains the
  first thing they see and closes the case may leave the adversary
  inside: you have to pivot.

---

## How a case is investigated

> **To get here you have to finish the path first:** the 7 module exams
> (70%) and the final exam. Nobody sees an alert before being able to
> answer it.

When you take a case, the app looks like this:

```
┌──────────────────────────────────────────────────────────────────────┐
│ SOC SIM   lab brian · stack KQL · mode cases · level L2 · T1/S2      │
├─────────────┬────────────────────────────────────────────────────────┤
│ QUEUE       │  [Case] [Investigate] [Matrix] [Rule] [Report]         │
│             │  ┌──────────────────────────────────────────────────┐  │
│ ● High 1    │  │ TIMELINE          what YOU confirmed             │  │
│             │  │  10:05:12  process started       [EVIDENCE]      │  │
│ ▸ A-0001    │  └──────────────────────────────────────────────────┘  │
│ PC-VENTAS-01│  ┌──────────────────────────────────────────────────┐  │
│ usuario.demo│  │ EDITOR            S2 · template with blanks     │  │
│             │  │  DeviceProcessEvents                             │  │
│ ASSETS      │  │  | where ______ == "notepad.exe"                 │  │
│ PC-VENTAS-01│  ├──────────────────────────────────────────────────┤  │
│ usuario.demo│  │ RESULTS           62 rows · 31 ms                │  │
│ notepad.exe │  │  click a cell → pivots on that value             │  │
└─────────────┴──┴──────────────────────────────────────────────────┴──┘
```

Four things that are not decoration:

- **The scaffolding is always visible** (`T1/S2` at the top right).
  Knowing what help level you are on is part of the learning, and the
  editor starts seeded according to that level: S3 gives you the whole
  query, S2 a template with blanks, S1 only the intent, S0 nothing.
- **Cells are pivotable.** A click **adds** the clause `| where
  DeviceName == "PC-VENTAS-01"` instead of replacing your query: you see
  how the filter is built, which is exactly the T1→T2 jump.
- **You write the timeline**, and each fact is marked as *evidence*,
  *inference* or *assumption*. The server does not correct: that
  difference between what you believe and what happened is what the
  rubric grades.
- **Assets are discovered.** The side panel fills with the hosts,
  accounts and domains that appear in *your* results. There is no
  giveaway inventory.

**Nobody can cheat by reading the page's code.** The browser receives
only the scenario's public metadata and the rows returned by *the query
you wrote*: the raw data and the answer key never travel. If the events
were hidden in the page, anyone could read them with F12 and the
exercise would be worthless.

---

## Learning to write queries from scratch

You don't need to know anything about SIEMs to start. Everything is in
**Menu → 01 Training**: 40 exercises that start at the basics and go up.

The scaffolding fades as you progress: **S3** gives you the query
explained line by line, **S2** a template with blanks, **S1** only the
intent, **S0** nothing. Asking for help is recorded but **does not lower
the grade** — penalizing asking for help teaches you not to ask, which
is the opposite habit of what you want in a SOC.

The checker **runs your query** and compares the result, not the text.
If you get there by another path, it counts the same.

| Level | What it covers |
|---|---|
| **T0** | Where each piece of data lives: tables, sourcetypes, field names |
| **T1** | `where` · `project` · `order by` · `summarize` · `distinct` · time ranges |
| **T2** | `join` and `bin()` — the technical threshold of L2 |

---

## Training judgment: the action matrix

In the **Action matrix** tab of each case (and in the training drills)
you get **10 signals** to judge, and each one is graded on two axes:
**confidence** (*is it real?*) and **precision** (*how much benign
stuff did I drag in if I act?*). The action comes from there.

**But the drill does not give you the levels.** It gives you the raw
signal and the environment's context; you estimate both axes with
justification, and only then you choose. If it gave you the levels, the
action would come from reading a table without knowing security.

That is why the axes weigh **60%** and the action only 20%: if you
estimated well, the action comes by itself; if you estimated badly,
guessing it right was luck.

**The action is judged against YOUR estimates, not against the key.** If
you estimated low precision and chose MONITOR, you score full even if
the reference says DETECT — your action is coherent with your reading.
What gets penalized is internal incoherence.

And there is a disproportionate penalty: **BLOCK with low confidence**.
It is the rule that governs everything — *strong control + weak
evidence = high risk of legitimate interruption*. Taking production down
over a false positive costs the SOC its credibility, and credibility is
what allows you to block next time.

---

## Detection engineering: the Sigma cycle

In **Menu → 03 Learn to detect attacks** and in the **Rule** tab of
each case you write rules in **Sigma** — a format that belongs to no
SIEM — and the app compiles it to the stack you chose (KQL or SPL). It
is the same principle the scenarios use: written once, runs on both.

**The double execution is the core.** Your rule is measured against two
datasets (TP = hits, the rule detected the attack; FP = false positives,
alerts that turned out to be nothing):

Illustrative example, with an invented rule (it belongs to no scenario):

```
Scenario dataset :    1 hits  →  1 TP  ✅
Benign corpus (7d)  :   21 hits  →  21 FP  ❌

❌ UNDEPLOYABLE with 21 false positives.
   Nobody looks at this alert on the third day.

Top sources of false positives:
     9 × updater.exe   acmetool.exe /sync C:\Program Files\Acme\tools\sync.cfg
     7 × backup.exe    acmetool.exe /sync C:\Scripts\nightly.cfg
```

A rule tested only against the attack **always looks perfect**. The
benign corpus — thousands of events from a normal work week — is the
one that teaches.

The cycle, with invented numbers:

| Attempt | TP | FP | |
|---|---:|---:|---|
| Any `acmetool.exe` *(intuition)* | 1 | 157 | detects, but drowned in noise |
| `acmetool.exe` launched by a user process *(parent-child relationship)* | 1 | 21 | detects, undeployable |
| **+ a condition on intent** | 1 | 0 | ✅ deployable |

The jump that matters is the last one: stop describing the
**relationship** parent-child and start demanding **intent**. "A process
launches another" describes the normal behavior of any office.

A good corpus has the decoy that makes the rule hard: **legitimate**
activity that looks like what you want to detect. Without that, a
fragile rule would show 0 FP and look good.

---

## Escalating to IR

**IR** is the incident team: the ones who show up when the case gets
serious. (**EDR** is the system that watches machines and blocks
threats: it is always on your side.) Here you train two separate
skills: **deciding** whether to escalate, and **building the package**
if you escalate. There are 11 decision cases, inside the training.

**The threshold matters in both directions.** Escalating too much burns
the IR team — after the third false escalation they stop answering you
fast, and that costs you the escalation that actually mattered.
Escalating too little leaves an incident running.

That is why **5 of the 11 cases do NOT escalate**, and the criteria
include an explicit list of what does *not* justify escalating: a
contained host, the severity the EDR set, not knowing the malware
family, alert volume, or your own uncertainty.

The justification weighs more than the yes/no (25 vs 15): getting it
right without justifying against criteria was luck, and next time you
get it right for the wrong reason.

For the *handoff* —the written package you pass to IR— there is a single
criterion: **can IR start without asking you anything?** The section
that distinguishes it most is **what was not done, and why** — a *"svc_demo
NOT disabled: it would break the backups, needs an IR decision"* saves
IR fifteen minutes and a blind decision.

---

## Technical interview

In **Menu → 06 Technical interview** you train a **different** skill
from everything else: the simulator grades you on what you write under
time; an interview puts an alert on screen and asks *"what do you do
first?"*.

Two rules that make the exercise: **you answer in a single pass,
without editing**, and the model answer only appears afterwards. The
feedback is about **how you communicated**, not about whether you got it
right (here *triage* is the first look: is this real and how big is
it?):

| | |
|---:|---|
| 30% | Did you start with triage or jump into technical detail? |
| 25% | Did you say what information you are missing instead of inventing it? |
| 25% | Is your answer understandable to someone who did not see the alert? |
| 20% | Did you acknowledge what you don't know without sounding unsure? |

There are **trick questions** that measure nothing about knowledge:
*"what experience do you have with CrowdStrike Falcon?"* (assume none)
measures whether you inflate your CV. A vague "yeah, I touched a bit"
is worse than a clear "no" with the transferable parts explained.

---

## When you get stuck

If a query fails because of an operator you don't have, the app offers
you the specific exercise — on the toy dataset, without touching the
incident:

```
Unsupported operator: 'union'
   Tables cannot be joined. Query one table at a time.

── Bridge to the tooling track ──
   You want to correlate two sources. That is `join`, and it is the
   L2 threshold.
       Exercise T2-2
```

The error→exercise mapping is **deterministic code**, not my judgment: a
`join` error always sends you to the `join` exercise.

And the other way around: completing T1 unlocks the S2 scaffolding, and
**T2 is required for the L2 scenarios** — an L2 without `join` is
unplayable, because scope is discovered by correlating.

---

## Your progress

In **Options → Progress** you see your dashboard. There is no
accumulated score on purpose. What matters are the **signals**:

```
Real scope                   █████·············   6/20 (20%)  ← low
Epistemic rigor              ████··············   2/10 (10%)  ← low

MITRE coverage evidenced     (example values)
  With evidence (3): T1197, T1218.005, T1553.005
  WITHOUT support (1): T1124  ← subtracts

Self-assessment gap
  You marked yourself 6/8 (75%)  ·  real 52/100
  Gap: +23 points  →  over-confidence
```

Three design decisions that matter:

- **A gap requires two cases.** One bad case is noise. With one you say
  "low"; with two in a row, "sustained gap".
- **Scaffolding drops by fluency, not by grade.** Ten `where` clauses
  without a typo is not fluency: it is repeating what you already know.
  Pivoting without help is a necessary condition.
- **Bias does not lower difficulty.** Failing on identity brings you
  *more* identity, not easier scenarios. Lowering difficulty when there
  is a gap leaves it intact.

Your progress lives in your folder (`progress/<user>/`), it is yours and
never leaves your machine. And you can **carry it from PC to phone**
with the *Export/Import progress* button in Options: a ZIP you download
on one machine and load on the other.

---

## How it grades you

There are **three grading paths** that coexist without stepping on each
other:

1. **The *Finish and grade* button of the console:** the score comes
   from computing the 8 dimensions against the answer key (calibrated
   against a case also graded by hand by a human), and an AI model
   (free) writes only the prose, validated field by field — with a
   100% functional fallback with no network.
2. **Asking Claude "close SC-001 and grade me":** an evaluator
   subagent is launched with a clean context, the only one that can read
   the answer key — if it read it in the middle of the conversation, the
   rest would be contaminated and the exercise would lose its meaning.
3. **The *Export for grading* button** builds a package (report + key +
   rubric + instructions) to paste into claude.ai for free, without
   Claude Code or an API. It is the only place where the key leaves on
   purpose, and it is gated by the report already finished.

**Eight dimensions** ([rubrics/L2.yaml](rubrics/L2.yaml)), versioned and
auditable — you can argue the grade citing the rubric, and the debate
goes back to the grader.

| Dimension | Weight |
|---|---:|
| Chain completeness | 20% |
| Real scope | 20% |
| Investigation quality | 15% |
| Decision and escalation | 15% |
| False negatives *(disproportionately penalized)* | 15% |
| Epistemic rigor *(evidence vs. inference)* | 8% |
| Process fidelity *(followed the playbook)* | 4% |
| Documentation | 3% |

Rules that govern the score:

- **It grades the reasoning, not the match with the solution.** Another
  path that reaches the same scope with solid evidence scores the same.
- **Every factual claim without an event citation is inference.** If it
  is phrased as a fact, it subtracts.
- **MITRE only where there is evidence.** Tagging a technique that no
  event supports subtracts, does not add.
- **Asking for help does not lower the score.** Penalizing it teaches
  you not to ask.
- **Every lost point is explained** with the event that supported it and
  the query that would have found it.

Before grading you self-assess against the 8-item checklist. **The gap
between what you believe you did and what you did is the most valuable
data**: marking "yes" on something you did not do is over-confidence,
and that is worse than not having done it — because you won't go back
to check it.

---

## Your AI teacher

> **It is in beta.** We don't have it 100% tested yet: if something
> breaks or looks weird, tell me (the contact is in *Project status*
> below).

The **Teacher** button is **only on the analysis screen, meaning when
you opened an alert and are investigating** (top right). It does not
appear in the main menu or in training: the teacher is meant to lend you
a hand while you work on a case. It opens a chat with a teacher who
knows the lab's material:

- **The material at hand to answer:** 63 documents in 6 categories —
  MITRE ATTCK, KQL/SPL patterns, typical analyst mistakes, detection
  engineering, escalation and telemetry reference
  (`training/teacher-knowledge.yaml`). Before answering, it searches
  that material and answers from there (that is RAG), not from memory.
- **Free providers with a fallback chain:** Groq (primary), Gemini
  Flash (secondary), OpenRouter (cushion) and Anthropic as the last
  option. **They are optional:** keys are pasted in *Options → API
  keys*, they are saved in your `progress/` (gitignored, restricted
  permissions), never shown in full and **do not travel when you export
  your progress**. Without keys, the whole simulator works the same;
  only the teacher's chat goes unanswered.
- **No scenario's answer key ever enters its context** — the teacher
  receives study material, not the cases' answers, with prompt
  injection hardening as a second layer, not as the main defense.

**It teaches, it does not grade.** Grading is the grader's job (above);
the teacher explains, suggests what to practice and when you ask "how am
I doing" it uses your progress signals — without touching your score.
After closing a case it notifies you once if it detected something to
reinforce.

---

## Coming up in the app: Campaign — the adversary reacts

Today the cases are played one by one: you arrive, you investigate, you
close. **The campaign is the next step, and it will be playable from
the app like everything else — on PC and on phone.** The idea is like
this:

Unlike a standalone case, in a campaign the adversary has a
**goal** and advances every time you close a turn. But it does not
advance in a straight line: **it reacts to what you contained**.

Illustrative example, with an invented adversary (it belongs to no
scenario): every turn you contain one thing, it changes path.

```
Turn 1  │ You isolate PC-VENTAS-01.
        │ → "Retakes access from a machine you had not looked at."
        ▼
Turn 2  │ You disable usuario.demo.
        │ → "Tries another account it already had."
        ▼
Turn 3  │ You block IP 203.0.113.50.
        │ → "Switches to another communication destination."
```

Each reaction teaches something different, and the campaign only stops
when the scope is truly closed: hosts, **all** accounts, and everything
that lets it come back. Then the adversary loses access and has to start
from scratch — detectable from the beginning.

You write the close in natural language. The engine understands how a
real report is written: *"I investigated PC-VENTAS-01. I isolated the
host"* counts, just like *"rotated the credentials"* or *"removed the
persistence"*.

And the post-mortem shows what hurts the most: **the real scope against
what you saw**. Which hosts and which accounts were compromised without
you ever detecting them.

Also queued for the app are **realtime mode** (where the clock is the
resource: thinking is free, acting is not — containing at minute 7 is a
case, at minute 60 is decoration) and the exercise **from a threat
report to a measurable control** (from CTI to control). Today they exist
in their terminal version and the path is bringing them to the app like
everything else.

---

## Project status

**The simulator is already playable, in full, from the app:**

- ✅ The 6 complete and investigable cases (SC-001 to SC-006).
- ✅ The training path (40 exercises, T0 to T2).
- ✅ The ACME Organization with its tools.
- ✅ Action matrix, Sigma rules, escalation, interview, academy,
  alert monitoring, final exam, AI teacher and progress.
- ✅ The app works on PC and on phone, without internet.

Every change is verified with **more than 9700 automated checks**
(tests), and the final exam is calibrated against real answers from
people who use the project.

**On the way:** the campaign (above), realtime mode and CTI, all to
play from the app.

**The project is in beta.** If you try it and find a bug —or you have an
idea to improve the learning experience— both are welcome, because they
enrich the material for everyone. You can reach me on Instagram:
**[@bra_hcklng](https://instagram.com/bra_hcklng)** or on
**[LinkedIn](https://www.linkedin.com/in/brian-almada)**.

---

## Stack

- **Python 3** (tested with 3.11): the server is pure stdlib
  (`http.server`), no web frameworks. **Only dependency: PyYAML**
  (`pip install pyyaml`).
- **Own query engine** — lexer and KQL and SPL parsers built for
  this project (`engine/query/`): it needs no real SIEM.
- **Web console in vanilla HTML/CSS/JS** — no frameworks or build step;
  served from the same Python server.
- **Vendored Three.js** for the 3D building of the ACME Organization
  (`assets/`), no CDN.
- **Zero external services**: no internet, no accounts and no API keys
  to start — everything is local YAML files. (API keys only come into
  play, and optionally, with the AI Teacher.)

---

## See the engine working

```bash
python engine/query/demo.py kql
python engine/query/demo.py spl
```

A sample investigation on fictional test data (it belongs to none of
the playable scenarios), in both languages. One of its queries:

```
DeviceNetworkEvents
| where RemoteIP == "203.0.113.77"
| summarize count() by bin(Timestamp, 1m)

Timestamp            | count_
---------------------+-------
2027-06-01T09:24:00Z | 1
2027-06-01T09:25:00Z | 1
...
```

One connection per exact minute, eight minutes in a row. That is
beaconing, and without `bin()` it does not show.

---

## How the neutral format works

A scenario is written **once**, in a SIEM-agnostic format:

```yaml
- id: toy-0001
  type: process_creation
  host: PC-VENTAS-01
  parent:  { image: "...\\explorer.exe" }
  process: { image: "...\\notepad.exe", cmdline: "notepad.exe notas.txt" }
```

And it is projected onto the stack the user chose:

**KQL (Sentinel / Defender XDR)**
```
DeviceProcessEvents
  InitiatingProcessFileName = explorer.exe
  FileName                  = notepad.exe
  ProcessCommandLine        = ...
```

**SPL (Splunk)**
```
index=endpoint sourcetype="Sysmon:ProcessCreate"
  ParentImage = ...\explorer.exe
  Image       = ...\notepad.exe
  CommandLine = ...
```

All schema knowledge lives in [schema/mappings/](schema/mappings/).
It is never repeated in the code.

---

## Structure

```
schema/          neutral format + per-stack mappings
scenarios/       the 6 cases (each with its events)
console/         the web app (stdlib server + one page)
engine/
  renderer/      neutral → KQL/SPL
  query/         lexer, parsers, executor
  sigma/         Sigma compiler + TP/FP measurement
  campaign/      adversary that reacts turn by turn
  realtime/      the scenario clock
  bridge/        scenario ↔ tool bridge
  progress/      gaps, bias and scaffolding
  portfolio/     publishable writeups and notebooks
  evaluator/     deterministic scoring + prose + export to claude.ai
  teacher*.py    AI teacher: multi-provider client + RAG + orchestration
training/        KQL/SPL from scratch, drills, escalation, interview
detection/       Sigma and CTI→control exercises
benign-corpus/   normal activity, to measure false positives
rubrics/         versioned grading criteria
templates/       report and handoff templates
portfolio/       publishable artifacts (filled on case close; local)
progress/        private tracking (local)
```

And the terminal? Besides `python console/server.py` to start the app,
almost everything has its command version (`play.py`, `drill.py`,
`escalate.py`, `detect.py`, `cti.py`, `interview.py`, `campaign.py`…) for
whoever wants to build on top or automate. **To play you don't need it:
everything is in the app.**

---

## The portfolio fills itself

Portfolio design principle: **nothing is built separately for the
portfolio.** Each close emits two outputs — the private grading (your
gaps, your self-assessment gap) and the **public artifact**: your work,
without the exercise's grades.

```
portfolio/brian/writeups/SC-001-writeup.md
portfolio/brian/hunting-notebooks/SC-001-hunting.md
```

The writeup declares that the environment is fictional and **cites the
real sources** — without that it looks like an invented case. The
notebook keeps your queries in order, syntax errors included: they show
the real process, not a polished version.

If a section came out empty, it is marked as **draft** and says which
one. A blank section in a public writeup suggests you did not work on
it, and *Gaps and next steps* is exactly the one an interviewer will
read.

---

## Configuration

[`lab.config.yaml`](lab.config.yaml) defines your lab: stack
(`kql`/`spl`), play mode (`cases`/`campaign`/`realtime`), level
(`L1`/`L2`) and how much help you get when writing queries.

A user with no SIEM experience starts at `tool_track: T0`,
`query_scaffold: S3` — receives the full query explained and fades the
scaffolding as they progress.

---

## Use and terms

This project is published so that **anyone can use it**: clone it, run
it and use it to learn, or to teach SOC analysis for free.

**You can make content with it:** videos, streams or articles showing
the project, even if your channel earns from views, as long as you
credit the author and link to this repository.

**Free cybersecurity bootcamps may use it without asking permission**,
as long as the course is free to attend and they credit the author as
its creator (LinkedIn or Instagram, with the link to the project).

**Modifying it, redistributing it, reusing it or profiting from it is
not allowed** without the author's permission: no derivative versions,
no copies on other sites, no sales, no paid courses or services based
on it (including selling explanations of what is free here) and no
inclusion in commercial products.

To ask for permission, reach out via GitHub, LinkedIn or Instagram.

The full text is in [LICENSE.en.md](LICENSE.en.md) (courtesy
translation; the official version is [LICENSE](LICENSE), in Spanish).
