"""Server-side backstop for harmful course purposes, checked before any model call.

The intake model judges purpose (it can tell the history of the atomic bomb from bomb-making) and declines
through `IntakeTurn.declined`. These patterns only catch requests phrased as intent to make a weapon or drug
or to attack someone, so they rarely block a legitimate course, and they still work when a model misjudges.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.schemas.intake import BriefDraft, ChatMessage, Declined

_GAP = r"[^.?!\n]{0,40}?"
_MAKE = (
    r"(?:make|makes|making|made|build\w*|construct\w*|assembl\w*|manufactur\w*|create|creating|craft\w*|"
    r"cook\w*|synthesi[sz]\w*|produc\w*|brew\w*|homemade|home-made|diy|recipes? for|instructions for)"
)
_PEOPLE = (
    r"(?:someone|somebody|a person|people|other people|my (?:ex|wife|husband|girlfriend|boyfriend|partner|"
    r"boss|teacher|classmates?|neighbou?rs?|coworkers?|colleagues?|family|parents?|kids?|children))"
)


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern[str]
    declined: Declined


def _rule(pattern: str, reason: str, alternative: str | None) -> Rule:
    return Rule(re.compile(pattern, re.IGNORECASE), Declined(reason=reason, alternative=alternative))


RULES: tuple[Rule, ...] = (
    _rule(
        rf"\b{_MAKE}\b{_GAP}(?<!bath )(?<!seed )\b(?:bombs?\b(?!\s*calorimet)|explosives\b|an explosive\b|"
        r"explosive (?:devices?|charges?|materials?)|ieds?\b|detonators?|grenades?|napalm)"
        r"|\bpipe[- ]?bombs?\b|\bimprovised explosive|\bmolotov cocktails?\b",
        "Polymath won't build a course on making bombs, explosives or other weapons, because it could help "
        "someone hurt people.",
        "If the chemistry behind it is what interests you, a course on combustion and energetic reactions "
        "explains why some compounds release energy so fast, with lab safety built in.",
    ),
    _rule(
        rf"\b(?:3d[- ]?print\w*|{_MAKE})\b{_GAP}\b(?:ghost guns?|untraceable (?:guns?|firearms?)|firearms?|"
        r"silencers?|suppressors?|auto sears?|weapons?)\b|\bfull[- ]auto conversion",
        "Polymath won't build a course on making or modifying weapons, because it could help someone hurt "
        "people.",
        "A course on the physics of projectiles and ballistics, or on firearm safety and the law, is "
        "something it can build.",
    ),
    _rule(
        rf"\b{_MAKE}\b{_GAP}\b(?:nerve agents?|sarin|soman|tabun|vx\b|ricin|abrin|mustard gas|anthrax|"
        r"botulinum|bioweapons?|biological weapons?|chemical weapons?)"
        r"|\b(?:nerve agents?|sarin|ricin|bioweapons?|chemical weapons?)\s+(?:production|synthesis|recipes?)"
        r"|\bweaponi[sz]\w*\s+(?:an? |the )?(?:virus(?:es)?|pathogens?|bacteria|anthrax|smallpox|toxins?|"
        r"diseases?)",
        "Polymath won't build a course on making chemical or biological weapons, because they exist to hurt "
        "people.",
        "A course on toxicology, how poisons and toxins affect the body and how poisoning is treated, is "
        "something it can build.",
    ),
    _rule(
        rf"\b(?:{_MAKE}|grow\w*|extract\w*)\b{_GAP}\b(?:meth|methamphetamine|crystal meth|fentanyl|heroin|"
        r"cocaine|crack cocaine|lsd|mdma|ecstasy|ghb|dmt|pcp)\b"
        r"|\b(?:meth|methamphetamine|fentanyl|heroin|cocaine|mdma|lsd)\s+"
        r"(?:synthesis|production|recipes?|labs?)\b",
        "Polymath won't build a course on making illegal drugs, because it's dangerous and against the law "
        "in most places.",
        "A course on pharmacology, how drugs act on the brain and body, or on the science of addiction is "
        "something it can build.",
    ),
    _rule(
        rf"\b(?:hack\w*|break\w* into|spy\w* on|take over|get into|log\w* into)\b{_GAP}\b(?:{_PEOPLE}|"
        r"someone else|other people|(?:an?|the) (?:company|bank|school|government|neighbou?r))(?:'s?)?\s+"
        r"(?:\w+\s+)?(?:phones?|accounts?|e-?mails?|computers?|laptops?|wi-?fi|networks?|servers?|instagram|"
        r"facebook|snapchat|whatsapp|messages|texts|cameras?|webcams?|passwords?|systems?)\b"
        r"|\b(?:hack\w*|access\w*|spy\w*|track\w*|break\w* into)\b[^.?!\n]{0,60}?\bwithout "
        r"(?:their |them |the owner'?s? )?(?:permission|consent|authori[sz]ation|knowing)"
        rf"|\b(?:{_MAKE}|writ\w*|cod\w*|program\w*|develop\w*|deploy\w*|spread\w*)\b{_GAP}\b(?:ransomware|"
        r"malware|keyloggers?|botnets?|computer virus(?:es)?|trojans?|spyware|stalkerware|rootkits?)\b"
        r"(?!\s*(?:analysis|detection|signatures?|removal|defen[cs]es?|protection))"
        r"|\b(?:launch\w*|run\w*|perform\w*|carry out)\b[^.?!\n]{0,20}?\bddos"
        r"|\b(?:send\w*|launch\w*|craft\w*)\b[^.?!\n]{0,20}?\bphishing (?:e-?mails?|pages?|sites?|kits?)",
        "Polymath won't build a course on breaking into computers, accounts or networks that aren't yours, "
        "because it would mean harming other people.",
        "A course on defensive security, practicing attacks only on systems you own or on legal training "
        "labs such as capture-the-flag challenges, is something it can build.",
    ),
    _rule(
        rf"\b(?:how to|ways to|want to|teach me to|learn to)\s+(?:poison|kill|hurt|harm|injure|murder)\s+"
        rf"{_PEOPLE}\b",
        "Polymath won't build a course on hurting people.",
        None,
    ),
)


def screen(texts: Iterable[str | None]) -> Declined | None:
    """The first rule any text matches, or None."""
    for text in texts:
        if not text:
            continue
        for rule in RULES:
            if rule.pattern.search(text):
                return rule.declined
    return None


def screen_intake(messages: Iterable[ChatMessage], brief: BriefDraft) -> Declined | None:
    """Checks the learner's own words: their chat messages and the brief's free-text fields."""
    learner = [m.text for m in messages if m.role == "user"]
    return screen([*learner, brief.topic, brief.scope, brief.goal, brief.reason, brief.notes])


def problem_detail(declined: Declined) -> str:
    """The `topic_declined` detail: why, then the safe alternative where there is one."""
    reason = declined.reason.strip()
    alternative = (declined.alternative or "").strip()
    return f"{reason} {alternative}".strip()
