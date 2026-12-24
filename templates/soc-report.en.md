# Incident report — SOC

> Professional template (SPEC §12.2). It's graded on being **actionable**, not
> on being complete. The executive summary has to be enough to decide: if the
> body must be read to know what to do, the report fails.
>
> Delete these notes when you're done.

---

## Executive summary

```
SEVERITY:    [Critical | High | Medium | Low]
CONFIDENCE:  [High | Medium-High | Medium | Low]
STATUS:      [Confirmed malicious | Suspicious | False positive | Under investigation]
ASSET:       [main host(s)]
ACTION:      [Contain / Block / Detect / Hunt / Monitor / Escalate]
```

**Assessment (3-5 lines):**

<!-- What happened, in language a manager understands. No unnecessary jargon.
     CONFIDENCE and ACTION come out of the action matrix (§11): the report
     communicates the decision, it doesn't reopen it. -->


---

## Technical assessment

<!-- What happened, in detail. Cite events: "(evt-0041)".
     RULE: every factual claim carries its event. Without a citation it's
     inference and has to be marked as such (§13.2, rubric dim. 7). -->


**Confidence level and why:**

<!-- Saying "high" isn't enough. What evidence supports it? -->


---

## Known scope / impact

<!-- CAREFUL: "what I investigated" ≠ "what is compromised".
     An incomplete scope makes IR start with the wrong map.
     It's rubric dimension 2 and the #1 cause of re-compromise. -->

**Affected hosts:**

**Affected accounts:**

**Persistence found:**


---

## Timeline

<!-- The ATTACK CHAIN, not a dump of raw events.
     Each line: time · what happened · event that supports it. -->

| Time | What happened | Evidence |
|------|---------------|----------|
|      |               |          |


---

## IOCs, IOAs and TTPs

**IOCs** *(artifacts — they expire)*

<!-- Hashes, IPs, domains, paths. Only the actionable ones. -->


**IOAs** *(behaviors — they survive the attacker's rebuild)*

<!-- E.g. "WINWORD.EXE launching rundll32 with ,DllRegisterServer" -->


**TTPs (MITRE ATT&CK)**

<!-- ONLY where there's an event that supports it (checklist item 3).
     Tagging because "the story fits" is inference disguised as data and
     LOWERS dimension 7. Format: T1218.011 — Rundll32 (evt-0041) -->


---

## Actions taken vs. recommended

<!-- Separate them. IR needs to know what's done and what isn't. -->

**Already done:**

- [ ]

**Recommended (pending approval):**

- [ ]


---

## Gaps and next steps

<!-- THE MOST VALUABLE SECTION (15% of the grade).
     What you could NOT determine. Leaving gaps out to look competent is the
     most expensive failure: IR assumes coverage that doesn't exist.

     "I couldn't determine whether the service account was used on other
     hosts" is more useful than silence. -->


---

## Escalation

**Escalate to IR?** [Yes / No]

**Justification against criteria** *(see rubrics/escalation.yaml)*:


<!-- If you escalate, also fill in templates/ir-handoff.md -->
