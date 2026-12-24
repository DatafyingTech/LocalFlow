"""IT words that the speech model writes down as everyday words: "poll request", "cube control", "sequel server".

Each entry is replaced only where the words around it leave no other meaning, so an ordinary sentence
("we need service now", "the piano is in tune", "a sequel to the book") is never touched. Public
vocabulary only; names and house words belong in the user's own dictionary, which comes after this list
and wins: a phrase that is in it is left to it.
"""
from __future__ import annotations

import re
from typing import Iterable

from .words import sentences

_GIT = "branch branches merge merged merging github gitlab bitbucket repo repos repository repositories commit commits rebase origin codebase"
_CONTAINER = "pod pods cluster clusters namespace deployment kubernetes container containers docker node nodes helm"

# (heard, meant, words of which one must be in the same sentence; "" = the phrase alone is certain)
_ENTRIES: list[tuple[str, str, str]] = [
    (r"(?:poll|pole) request(s?)", r"pull request\1", _GIT + " review reviews reviewed reviewer reviewers code"),
    (r"pool request(s?)", r"pull request\1", _GIT),
    (r"git hub", "GitHub", ""),
    (r"get hub(?! cap| caps)", "GitHub", _GIT + " push pushed clone"),
    (r"git lab", "GitLab", ""),
    (r"get lab(?! (?:results?|work|tests?|reports?|coats?|time))", "GitLab", _GIT + " pipeline"),
    (r"(a|the|our|your|my|this|every) get (repo|repository|branch|hooks?|commit)", r"\1 git \2", ""),
    (r"(^|run |do a |do |use |using |then |a |after |with )get (commit|push|pull|clone|rebase|stash|checkout)(?! (?:rights|tabs))", r"\1git \2",
     "branch branches repo repository origin remote github gitlab bitbucket"),
    (r"[ckq]u?berne(?:ts|tes|tis|tties)|kubernets", "Kubernetes", ""),
    (r"(?:cuba|cube|cooper|cuber|kuber|kube) (?:or nets|ernets|netties|nettis|nets)", "Kubernetes", _CONTAINER + " deploy deployed"),
    (r"cubectil|cubectl|kube ?ctl|cube ctl", "kubectl", ""),
    (r"(?:cube|kube|cuba) (?:control|cuddle)", "kubectl", _CONTAINER),
    (r"engine[ -](?:x|ex)", "nginx", "config configuration proxy reverse docker apache web webserver php"),
    (r"(tickets?|incidents?|notes) (in|into|to|from) service now", r"\1 \2 ServiceNow", ""),
    (r"service now (tickets?|incidents?|portal|instance|queue)", r"ServiceNow \1", ""),
    (r"(to|by|from|via|through|using|microsoft|in|into) in tune(?! with)", r"\1 Intune",
     "laptop laptops device devices enroll enrolled policy policies computer computers microsoft azure app apps"),
    (r"intun|intuin", "Intune", ""),
    (r"power shell(?! games?)", "PowerShell", "script scripts command commands administrator admin run open windows module cmdlet"),
    (r"share ?point(?! of\b)", "SharePoint", "site sites file files folder folders document documents library microsoft onedrive teams"),
    (r"(my|the|your|his|her|their|our|microsoft) one drive(?! (?:that|which|we|i|you|he|she|they|to)\b)", r"\1 OneDrive",
     "sync syncs synced syncing folder sharepoint cloud account microsoft"),
    (r"(a|the|as|valid|parse|parses|return|returns|this|that|as a) jason (file|format|object|response|payload|string|schema|body|array|output)",
     r"\1 JSON \2", ""),
    (r"yammel", "YAML", ""),
    (r"my sequel (database|databases|server|servers|query|container|instance)", r"MySQL \1", ""),
    (r"sequel (query|queries|server|servers|database|databases|injection|statement|statements)", r"SQL \1", ""),
    (r"post ?gress? sequel|postgre sequel", "PostgreSQL", ""),
    (r"post gress?|postgress", "Postgres", ""),
    (r"(?:number|numb|num) (?:pi|pie|py)", "NumPy", "python pandas matplotlib scipy import"),
    (r"pie torch", "PyTorch", "python model models tensor gpu cuda install training"),
    (r"jupiter (notebooks?|lab)", r"Jupyter \1", "python kernel cell cells pandas code"),
    (r"(with|in|into|to|via|through|from|using) octa", r"\1 Okta", ""),
    (r"hyper v", "Hyper-V", "host hosts vm vms virtual server windows machine machines"),
    (r"(?-i:V ?S) code", "VS Code", ""),
    (r"java script", "JavaScript", ""),
    (r"(node|next) js", lambda m: m.group(1).capitalize() + ".js", ""),
    (r"bit locker", "BitLocker", "recovery key drive drives laptop encryption encrypted windows device"),
    (r"(with|via|through|using|open|install|on) team viewer(?! (?:numbers|ratings))", r"\1 TeamViewer", ""),
    (r"reg ex", "regex", ""),
    (r"(dns|browser|redis|cpu|disk) cash", r"\1 cache", ""),
    (r"cash and cookies", "cache and cookies", "browser chrome edge firefox safari"),
    (r"(?-i:CI,? ?CD)", "CI/CD", ""),
    (r"chat (?:g ?p ?t|g ?b ?t)", "ChatGPT", ""),
    (r"(microsoft|github|office) co-? ?pilot", r"\1 Copilot", ""),
    (r"web hook(s?)", r"webhook\1", ""),
    (r"fire wall(s?)", r"firewall\1", ""),
    (r"fishing (e-?mails?|link|links)", r"phishing \1", "clicked click suspicious password passwords spam scam security credentials malware"),
    (r"(the|a|our|your) read me", r"\1 README", "github gitlab repo repository markdown"),
    (r"terra form", "Terraform", "aws azure cloud module modules state provider servers infrastructure"),
    (r"azure a ?d", "Azure AD", ""),
]
_RULES = [(re.compile(rf"(?<![\w'’-])(?:{heard})(?![\w'’-])", re.IGNORECASE), meant, frozenset(near.split())) for heard, meant, near in _ENTRIES]
_ANY = re.compile("|".join(rf"(?:{r.pattern})" for r, _, _ in _RULES).replace("(?-i:", "(?:"), re.IGNORECASE)


def _in_sentence(text: str, own: list[re.Pattern[str]]) -> str:
    for rule, meant, near in _RULES:
        def swap(m: re.Match[str]) -> str:
            around = set(re.findall(r"[\w'-]+", (text[: m.start()] + " " + text[m.end():]).lower()))
            if near and not near & around or any(p.search(m.group(0)) for p in own):
                return m.group(0)
            new = meant(m) if callable(meant) else m.expand(meant)
            # keep the capital of a sentence that opens with it, unless the word has its own spelling
            return new[0].upper() + new[1:] if m.group(0)[0].isupper() and new[:1].islower() and new not in ("nginx", "kubectl") else new
        text = rule.sub(swap, text)
    return text


def correct_jargon(text: str, dictionary: Iterable[str] = ()) -> str:
    """`dictionary`: the phrases that the user's own dictionary takes care of."""
    if not _ANY.search(text):
        return text
    own = [re.compile(rf"(?<!\w){re.escape(str(p))}(?!\w)", re.IGNORECASE) for p in dictionary if str(p).strip()]
    out, pos = "", 0
    for s in sentences(text):
        at = text.index(s, pos)
        out += text[pos:at] + _in_sentence(s, own)
        pos = at + len(s)
    return out + text[pos:]
