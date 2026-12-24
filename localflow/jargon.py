"""IT words that the speech model writes down as everyday words: "poll request", "cube control", "sequel server".

A neighbour that also fits everyday speech ("review", "branch", "container", "key") is weak evidence and
counts one point; a word that only IT uses ("GitHub", "Kubernetes", "encrypted") counts two. Most entries
need two points in the same sentence. The word right after the phrase counts too: "disk cash box" and
"sequel server friend" are compounds of their own, so nothing is changed there. In doubt the words stay:
a misheard word is easy to see, a changed one is not.

Public vocabulary only. Names and house words belong in the user's own dictionary, which comes after this
list and wins: a phrase that is in it is left to it.
"""
from __future__ import annotations

import re
from typing import Iterable

from .words import FUNCTION_WORDS, VERBS, sentences

_POINTS = {w: 1 for w in """
branch branches merge merged merging review reviews reviewed reviewer reviewers comments commit commits push pushed clone main repository
pod pods cluster clusters node nodes container containers deployment deploy deployed helm restart server servers config proxy reverse web
import table tables query database databases backup restore instance rows schema index site page app code browser cookies clear delete
laptop laptops device devices policy policies computer computers file files folder folders document documents drive
recovery windows host virtual machine clicked click link links suspicious spam scam security report traffic rule rules blocks block
fire fires fired event request post send sends uses script scripts command run down cell cells state module modules
""".split()}
_POINTS.update({w: 2 for w in """
github gitlab bitbucket repo repos rebase codebase kubernetes docker kubectl namespace apache php webserver python pandas matplotlib scipy
javascript typescript react html css api url endpoint payload json parse parses chrome firefox microsoft azure aws intune enroll enrolled sync
syncs synced syncing administrator admin cmdlet encryption encrypted password passwords credentials malware port ports network router vpn vm vms
sql markdown pipeline
""".split()})

_ANY, _FREE, _END = "any", "free", "end"  # what may come right after the phrase: anything | no noun | the end of the thought
# (heard, meant, points needed, what may follow, words that rule it out)
_ENTRIES: list[tuple[str, object, int, str, str]] = [
    (r"pool request(s?)", r"pull request\1", 3, _FREE, "swimming hotel party road"),  # a pool is a thing of its own
    (r"(?:poll|pole) request(s?)", r"pull request\1", 2, _FREE, "ballot vote votes voters election union mayor survey swimming hotel"),
    (r"git hub", "GitHub", 0, _ANY, ""),
    (r"(on|to|from|in|via|into) get hub", r"\1 GitHub", 1, _FREE, ""),
    (r"git lab", "GitLab", 0, _ANY, ""),
    (r"(on|to|from|in|via|into) get lab", r"\1 GitLab", 2, _FREE, ""),
    (r"(a|the|our|your|my|this|every) get (repo|repository|branch|commit)", r"\1 git \2", 0, _ANY, ""),
    (r"(run |do a |do )get (commit|push|pull|clone|rebase|stash|checkout)", r"\1git \2", 1, _FREE, ""),
    (r"[ckq]u?berne(?:ts|tes|tis|tties)|kubernets", "Kubernetes", 0, _ANY, ""),
    (r"(?:cuba|cube|cooper|cuber|kuber|kube) (?:or nets|ernets|netties|nettis|nets)", "Kubernetes", 1, _ANY, ""),
    (r"cubectil|cubectl|kube ?ctl|cube ctl", "kubectl", 0, _ANY, ""),
    (r"(?:cube|kube|cuba) (?:control|cuddle)", "kubectl", 2, _FREE, "puzzle toy game"),
    (r"engine[ -](?:x|ex)", "nginx", 2, _FREE, "car engine piston pistons plane takeoff motor"),
    (r"(tickets?|incidents?) (in|into|to|from) service now", r"\1 \2 ServiceNow", 0, _END, ""),
    (r"service now (tickets?|incidents?)", r"ServiceNow \1", 0, _FREE, ""),
    (r"(to|by|from|via|through|using|microsoft) in tune", r"\1 Intune", 1, _END, ""),
    (r"intun|intuin", "Intune", 0, _ANY, ""),
    (r"power shell (scripts?|cmdlets?|modules?|prompt|window)", r"PowerShell \1", 0, _FREE, ""),
    (r"power shell", "PowerShell", 2, _FREE, ""),
    (r"(on|to|in|from|into|via|onto|microsoft) share ?point", r"\1 SharePoint", 1, _END, ""),
    (r"share point (site|sites|library)", r"SharePoint \1", 0, _FREE, ""),
    (r"(my|the|your|his|her|their|our|microsoft) one drive( folder)?(?! (?:that|which|we|i|you|he|she|they|to)\b)", r"\1 OneDrive\2", 2, _FREE, ""),
    (r"(as an? |as |valid )jason( file| format| object| string|)", r"\1JSON\2", 0, _END, "sent said name"),
    (r"(an?|the|this|that|parse|parses|returns?) jason (file|format|object|response|payload|string|schema|body|array|output)",
     r"\1 JSON \2", 2, _FREE, ""),
    (r"yammel", "YAML", 0, _ANY, ""),
    (r"my sequel (database|databases|server|servers|container|instance)", r"MySQL \1", 1, _FREE, "book film movie publisher author novel"),
    (r"sequel (query|queries|server|servers|database|databases|injection|statements?)", r"SQL \1", 1, _FREE,
     "book film movie publisher author novel studio club fans"),
    (r"post ?gress? sequel|postgre sequel", "PostgreSQL", 0, _ANY, ""),
    (r"postgress|post gress?(?= (?:databases?|servers?)\b)", "Postgres", 0, _ANY, ""),
    (r"(import|install|with|use|using|and) (?:number|numb|num) (?:pi|pie|py)", r"\1 NumPy", 2, _FREE, ""),
    (r"pie torch", "PyTorch", 2, _FREE, ""),
    (r"jupiter (notebooks?|lab)", r"Jupyter \1", 2, _FREE, "planet club stickers"),
    (r"(with|in|into|to|via|through|from|using) octa", r"\1 Okta", 0, _END, ""),
    (r"hyper v (hosts?|servers?|vms?|manager|machines?)", r"Hyper-V \1", 0, _FREE, ""),
    (r"(?-i:V ?S) code", "VS Code", 0, _ANY, ""),
    (r"java script", "JavaScript", 1, _FREE, "coffee"),
    (r"(node|next) js", lambda m: m.group(1).capitalize() + ".js", 0, _ANY, ""),
    (r"(?:(?<=on )|(?<=off )|(?<=enable )|(?<=disable )|(?<=suspend ))bit locker", "BitLocker", 1, _FREE, ""),
    (r"bit locker (recovery key|recovery|encryption)", r"BitLocker \1", 0, _FREE, ""),
    (r"(with|via|through|using|install|on) team viewer", r"\1 TeamViewer", 0, _END, ""),
    (r"reg ex", "regex", 0, _FREE, ""),
    (r"((?:flush|clear|empty|delete|check|purge)(?:ed|s|ing)? (?:the |your |my |its )?(?:dns|browser|redis|disk) )cash", r"\1cache", 0, _FREE, ""),
    (r"cash and cookies", "cache and cookies", 3, _FREE, ""),
    (r"(?-i:CI,? ?CD)", "CI/CD", 0, _ANY, ""),
    (r"chat (?:g ?p ?t|g ?b ?t)", "ChatGPT", 0, _ANY, ""),
    (r"(microsoft|github) co-? ?pilot", r"\1 Copilot", 0, _FREE, ""),
    (r"web hook(s?)", r"webhook\1", 1, _FREE, "spider fish wall hang coat"),
    (r"fire wall(s?)", r"firewall\1", 2, _FREE, "brick garage garages smoke house paint painted"),
    (r"fishing (e-?mails?|link|links)", r"phishing \1", 2, _FREE, "club boat trip lake fish gear rod shop member members"),
    (r"(in|to|into|of|write|update|edit|the) (the |our )?read me", r"\1 \2README", 2, _END, "story book"),
    (r"terra form", "Terraform", 2, _FREE, "garden clay planet mars"),
    (r"azure a ?d", "Azure AD", 0, _ANY, ""),
]
_RULES = [(re.compile(rf"(?<![\w'’-])(?:{heard})(?![\w'’-])", re.IGNORECASE), meant, need, after, frozenset(veto.split()))
          for heard, meant, need, after, veto in _ENTRIES]
_ANYWHERE = re.compile("|".join(rf"(?:{r[0].pattern})" for r in _RULES).replace("(?-i:", "(?:"), re.IGNORECASE)
_MORE_VERBS = {"need", "block", "fail", "return", "support", "show", "allow", "expire", "sync", "contain", "work", "crash", "respond", "use"}
_GOES_ON = {"and", "but", "or", "so", "because", "for", "with", "before", "after", "when", "if", "on", "in", "file"}


def _is_free(word: str) -> bool:
    """A word that can follow a finished noun: a small word or a verb, but no further noun."""
    w = word.lower()
    return w in FUNCTION_WORDS or w in VERBS or any(
        w == v + e or w == v.rstrip("e") + e for v in VERBS | _MORE_VERBS for e in ("s", "es", "ed")) or w.endswith("ly")


def _in_sentence(text: str, own: list[re.Pattern[str]]) -> str:
    for rule, meant, need, after, veto in _RULES:
        def swap(m: re.Match[str]) -> str:
            around = re.findall(r"[\w'-]+", (text[: m.start()] + " " + text[m.end():]).lower())
            follow = re.match(r"[ \t]+([\w'’-]+)", text[m.end():])
            if follow and after == _END and follow.group(1).lower() not in _GOES_ON:
                return m.group(0)
            if follow and after == _FREE and not _is_free(follow.group(1)):
                return m.group(0)
            if sum(_POINTS.get(w, 0) for w in set(around)) < need or veto & set(around) or any(p.search(m.group(0)) for p in own):
                return m.group(0)
            new = meant(m) if callable(meant) else m.expand(meant)
            # keep the capital of a sentence that opens with it, unless the word has its own spelling
            return new[0].upper() + new[1:] if m.group(0)[0].isupper() and new[:1].islower() and new not in ("nginx", "kubectl") else new
        text = rule.sub(swap, text)
    return text


def correct_jargon(text: str, dictionary: Iterable[str] = ()) -> str:
    """`dictionary`: the phrases that the user's own dictionary takes care of."""
    if not _ANYWHERE.search(text):
        return text
    own = [re.compile(rf"(?<!\w){re.escape(str(p))}(?!\w)", re.IGNORECASE) for p in dictionary if str(p).strip()]
    out, pos = "", 0
    for s in sentences(text):
        at = text.index(s, pos)
        out += text[pos:at] + _in_sentence(s, own)
        pos = at + len(s)
    return out + text[pos:]
