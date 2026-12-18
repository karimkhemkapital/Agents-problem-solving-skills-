import json
import re

from .memory import clean, dump, key, norm

OBSERVE = {
    "read_file",
    "search_files",
    "list_files",
    "skill_view",
    "skills_list",
    "memory_search",
    "session_search",
    "web_search",
    "web_extract",
    "vision_analyze",
    "read_terminal",
    "clarify",
    "process_list",
}
CONTROL = "introspection_180"


def describe(name, args):
    a = args if isinstance(args, dict) else {}
    cmd = str(a.get("command", "")).strip()
    path = clean(a.get("path") or a.get("file_path") or a.get("target") or "", 150)
    line = norm(cmd)
    consult = name in OBSERVE
    if name == "terminal" and not re.search(r"[;&|<>$" + chr(96) + r"\r\n()]", cmd):
        # Explicitly distinguish the installed notebook reader from writes and executions.
        consult = bool(
            re.match(
                r"^(?:cat|ls|pwd|head|tail|rg|grep|wc|dir|get-content|get-childitem|git\s+(?:status|diff|log))\b",
                cmd,
                re.IGNORECASE,
            )
        )
    if name == "terminal" and re.fullmatch(
        r'(?:"\$BASH"|bash|/usr/bin/bash)\s+"[^"]*/jupyter/scripts/nb\.sh"\s+(?:scan|check|audit|index|map|find|read|review|list)\b[^;&|<>$'
        + chr(96)
        + r"\r\n()]*",
        cmd,
    ):
        consult = True
    if name == "terminal" and not path:
        path = " ".join(re.findall(r"(?i)[\w.-]+\.(?:py|ipynb|md|yaml|json|csv|txt)\b", cmd)[:3])
    family = "edit" if name in {"patch", "write_file", "edit_file", "apply_patch"} else name
    if name == "terminal":
        concise = re.sub(r"^(?:cd [^;&]+(?:&&|;)\s*)", "", cmd)
        concise = re.sub(
            r"\b(?:python(?:3(?:\.\d+)?)?(?:\.exe)?|py)\b", "python", concise, flags=re.IGNORECASE
        )
        signature = norm(re.sub(r"\s+--?(?:verbose|quiet|v|q)\b", "", concise))
    else:
        signature = dump(
            {
                k: v
                for k, v in a.items()
                if k
                not in ("timeout", "description", "reason", "background", "workdir_description")
            }
        )
    return dict(
        tool=clean(name, 80),
        target=path,
        read=consult,
        signature=key((family, signature)),
        group=key((family, norm(path) or line[:60])) if consult else "solution",
    )


def outcome(result, status, error_type):
    if status in ("blocked", "cancelled", "canceled", "skipped", "denied") or error_type in (
        "plugin_block",
        "approval_denied",
        "user_denied",
    ):
        return "ignored", "interruption ou refus"
    try:
        o = json.loads(result) if isinstance(result, str) else result
    except Exception:
        o = None
    reason = ""
    if isinstance(o, dict):
        if o.get("error"):
            reason = "error"
        if o.get("success") is False or o.get("ok") is False:
            reason = "success=false"
        for k in ("exit_code", "returncode", "return_code"):
            if str(o.get(k, "")).lstrip("-").isdigit() and int(o[k]) != 0:
                reason = k + "=" + str(o[k])
        if o.get("status") in ("failed", "error", "timeout"):
            reason = o["status"]
    if status in ("error", "failed", "timeout") or error_type:
        reason = reason or clean(error_type) or "error"
    return ("failed", reason) if reason else ("observed", "outil terminé, objectif à vérifier")
