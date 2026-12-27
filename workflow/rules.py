"""Who handles what, in which order. Pure data, no Django."""
LEVEL_ROLES = {"media": "hod", "hod": "hod", "elder": "elder", "council": "council_member", "pastor": "pastor"}
CHAINS = {
    "letter": ["hod", "elder", "council"],
    "treasury": ["hod", "elder", "council"],
    "speaker": ["hod", "elder", "council", "pastor"],
    "poster": ["media", "council"],
}
# Levels that never move up on their own; they only get reminders.
NO_ESCALATE = {("poster", "media")}
_DECIDE = {"approve", "reject", "request_changes"}
ACTIONS = {
    ("letter", "hod"): {"forward", "send_back"},
    ("letter", "elder"): set(_DECIDE),
    ("letter", "council"): _DECIDE | {"refer_churchboard"},
    ("treasury", "hod"): {"forward", "send_back"},
    ("treasury", "elder"): set(_DECIDE),
    ("treasury", "council"): set(_DECIDE),
    # Speakers: elders and the Council only forward. The Pastor alone approves.
    ("poster", "media"): {"upload"},
    ("poster", "council"): {"approve", "reject", "request_changes"},
    ("speaker", "hod"): {"forward", "send_back"},
    ("speaker", "elder"): {"forward", "send_back"},
    ("speaker", "council"): {"forward", "send_back"},
    ("speaker", "pastor"): {"approve", "reject"},
}


def start_level(kind, origin_unit_kind):
    """A ministry starts at its HOD. A department's own request skips the HOD step."""
    chain = CHAINS[kind]
    skip = 1 if origin_unit_kind == "department" else 0
    return chain[min(skip, len(chain) - 1)]


def next_level(kind, level):
    chain = CHAINS[kind]
    i = chain.index(level)
    return chain[i + 1] if i + 1 < len(chain) else None
