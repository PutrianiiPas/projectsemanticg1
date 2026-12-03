"""Text normalisation shared by BPMN and source code.

Both sides go through the same pipeline so that a BPMN label such as
"Approve High-Value Order" and an identifier such as ``evaluateOrderApproval``
end up in the same vocabulary space:

    split identifiers -> lowercase -> translate (ID -> EN) -> drop stopwords -> stem -> concept
"""

from __future__ import annotations

import re
from functools import lru_cache

# --------------------------------------------------------------------------- #
# Stopwords
# --------------------------------------------------------------------------- #

ENGLISH_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "by", "with", "from",
    "at", "as", "is", "are", "be", "been", "was", "were", "it", "its", "this", "that",
    "these", "those", "into", "if", "then", "else", "than", "so", "not", "no", "yes",
    "do", "does", "done", "has", "have", "had", "will", "would", "can", "could", "should",
    "may", "might", "must", "shall", "any", "all", "each", "per", "via", "after", "before",
    "when", "while", "where", "which", "who", "what", "how", "there", "here", "our", "your",
    "their", "we", "you", "they", "he", "she", "him", "her", "them", "us", "i", "me", "my",
    "also", "only", "just", "more", "most", "some", "such", "other", "same", "over", "under",
    "up", "down", "out", "about", "again", "once", "very", "too", "own", "both", "few",
    "e", "g", "eg", "ie", "etc", "still", "already", "whether", "every", "within", "without",
    "being", "make", "made", "new", "using", "use", "used",
}

# Programming keywords / boilerplate that carry no business meaning.
CODE_STOPWORDS = {
    "const", "let", "var", "function", "return", "async", "await", "public", "private",
    "protected", "static", "readonly", "import", "export", "default", "class", "interface",
    "type", "extends", "implements", "new", "this", "self", "super", "null", "undefined",
    "true", "false", "none", "void", "string", "number", "boolean", "any", "unknown", "never",
    "promise", "array", "object", "map", "set", "list", "dict", "int", "float", "str", "bool",
    "def", "pass", "lambda", "try", "catch", "except", "finally", "throw", "throws", "raise",
    "switch", "case", "break", "continue", "for", "while", "do", "of", "in", "instanceof",
    "typeof", "require", "module", "exports", "package", "namespace", "using", "func", "go",
    "struct", "enum", "abstract", "final", "override", "virtual", "get", "set", "args",
    "kwargs", "param", "params", "props", "res", "req", "ctx", "err", "error", "data",
    "result", "results", "value", "values", "item", "items", "obj", "tmp", "temp", "id", "ids",
    "fn", "cb", "callback", "util", "utils", "helper", "helpers", "index", "src", "lib", "ts",
    "tsx", "js", "jsx", "py", "java", "console", "log", "json", "length", "push", "then",
    "todo", "fixme", "http", "https", "www", "com", "org", "spec", "bpmn", "model",
    "task", "service", "process",  # BPMN element words that would match every service file
}

INDONESIAN_STOPWORDS = {
    "dan", "atau", "yang", "di", "ke", "dari", "untuk", "dengan", "pada", "dalam", "ini",
    "itu", "akan", "sudah", "belum", "oleh", "jika", "maka", "agar", "bila", "sebagai",
    "adalah", "para", "serta", "tidak", "ya", "juga", "telah", "bagi", "tersebut",
}

STOPWORDS = ENGLISH_STOPWORDS | CODE_STOPWORDS | INDONESIAN_STOPWORDS

# --------------------------------------------------------------------------- #
# Indonesian -> English glossary (BPMN labels are often written in Indonesian
# while code identifiers are in English).
# --------------------------------------------------------------------------- #

ID_TO_EN = {
    "pesanan": "order", "order": "order", "pembelian": "purchase", "pembayaran": "payment",
    "bayar": "pay", "membayar": "pay", "tagihan": "invoice", "faktur": "invoice",
    "pelanggan": "customer", "konsumen": "customer", "pengguna": "user", "produk": "product",
    "barang": "item", "stok": "stock", "persediaan": "inventory", "gudang": "warehouse",
    "pengiriman": "shipping", "kirim": "send", "mengirim": "send", "kirimkan": "send",
    "notifikasi": "notification", "pemberitahuan": "notification", "beritahu": "notify",
    "setujui": "approve", "menyetujui": "approve", "persetujuan": "approval", "setuju": "approve",
    "tolak": "reject", "menolak": "reject", "penolakan": "rejection", "batal": "cancel",
    "batalkan": "cancel", "pembatalan": "cancellation", "verifikasi": "verify",
    "memverifikasi": "verify", "validasi": "validate", "periksa": "check", "cek": "check",
    "memeriksa": "check", "pemeriksaan": "check", "otorisasi": "authorization",
    "terima": "receive", "menerima": "receive", "penerimaan": "receive", "buat": "create",
    "membuat": "create", "simpan": "save", "menyimpan": "save", "perbarui": "update",
    "memperbarui": "update", "hapus": "delete", "menghapus": "delete", "hitung": "calculate",
    "menghitung": "calculate", "harga": "price", "diskon": "discount", "pajak": "tax",
    "jumlah": "amount", "nominal": "amount", "total": "total", "tinggi": "high", "besar": "high",
    "nilai": "value", "rendah": "low", "keterlambatan": "delay", "terlambat": "delay",
    "tunda": "delay", "penundaan": "delay", "laporan": "report", "pengembalian": "refund",
    "refund": "refund", "akun": "account", "masuk": "login", "daftar": "register",
    "alamat": "address", "kurir": "courier", "status": "status", "konfirmasi": "confirm",
    "mengonfirmasi": "confirm", "selesai": "complete", "proses": "process", "tugas": "task",
    "manajer": "manager", "keuangan": "finance", "admin": "admin", "email": "email",
    "pesan": "message", "rincian": "detail", "detail": "detail", "ulasan": "review",
    "tinjau": "review", "meninjau": "review", "senior": "senior",
}

# --------------------------------------------------------------------------- #
# Stemming + concept groups
# --------------------------------------------------------------------------- #

# Irregular / domain forms mapped to one canonical stem before generic stemming.
CANONICAL = {
    "notify": "notif", "notification": "notif", "notifications": "notif", "notified": "notif",
    "notifier": "notif", "notice": "notif",
    "verify": "verif", "verification": "verif", "verified": "verif", "verifier": "verif",
    "verifying": "verif",
    "validate": "valid", "validation": "valid", "validator": "valid", "validated": "valid",
    "validating": "valid", "valid": "valid", "invalid": "valid",
    "authorize": "author", "authorise": "author", "authorization": "author",
    "authorisation": "author", "authorized": "author", "auth": "author",
    "pay": "pay", "payment": "pay", "payments": "pay", "paid": "pay", "payer": "pay",
    "ship": "ship", "shipping": "ship", "shipment": "ship", "shipped": "ship",
    "deliver": "deliver", "delivery": "deliver", "delivered": "deliver",
    "inventory": "inventori", "inventories": "inventori",
    "approve": "approv", "approval": "approv", "approved": "approv", "approver": "approv",
    "approving": "approv", "approvals": "approv",
    "reject": "reject", "rejection": "reject", "rejected": "reject",
    "cancel": "cancel", "cancellation": "cancel", "cancelled": "cancel", "canceled": "cancel",
    "receive": "receiv", "received": "receiv", "receipt": "receiv",
    "calculate": "calcul", "calculation": "calcul", "calculator": "calcul", "calc": "calcul",
    "fulfil": "fulfil", "fulfill": "fulfil", "fulfillment": "fulfil", "fulfilment": "fulfil",
    "repository": "repo", "repo": "repo", "repositories": "repo",
    "controller": "control", "controllers": "control",
    "email": "email", "emails": "email", "mail": "email", "mailer": "email",
    "sms": "sms", "message": "messag", "messages": "messag", "messaging": "messag",
    "delay": "delay", "delayed": "delay", "delays": "delay", "late": "delay",
    "threshold": "threshold", "thresholds": "threshold", "limit": "threshold",
    "amount": "amount", "amounts": "amount", "total": "amount", "totalamount": "amount",
}

# Words that mean roughly the same thing in business processes. Used for
# query expansion (with a lower weight) and for explanations.
# Groups are written as plain words and stemmed at import time, so they always
# agree with the stemmer.
CONCEPT_WORDS: list[list[str]] = [
    ["approve", "authorize", "confirm", "accept", "review", "escalate"],
    ["verify", "validate", "check", "inspect", "evaluate", "assess"],
    ["notify", "send", "email", "alert", "message", "sms", "inform"],
    ["pay", "charge", "transaction", "billing", "invoice", "refund", "gateway"],
    ["order", "purchase", "checkout", "cart"],
    ["ship", "deliver", "courier", "fulfill", "dispatch", "track"],
    ["stock", "inventory", "warehouse", "reserve", "availability"],
    ["reject", "cancel", "decline", "deny", "void"],
    ["customer", "client", "buyer", "user", "account"],
    ["delay", "postpone", "backorder", "wait", "late", "eta"],
    ["amount", "price", "cost", "value", "threshold"],
    ["receive", "submit", "create", "place"],
]

_SUFFIXES = (
    "izations", "ization", "ations", "ation", "ments", "ment", "ings", "ing", "ions", "ion",
    "ers", "er", "ies", "ied", "ed", "es", "ly", "al", "s", "e", "y",
)

_CAMEL_1 = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_2 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]+")
_DIGITS = re.compile(r"(\d+)")


def split_identifier(text: str) -> list[str]:
    """``evaluateOrderApproval`` -> ['evaluate', 'order', 'approval'];
    ``MAX_RETRY_count`` -> ['max', 'retry', 'count']; 'High-Value' -> ['high', 'value']."""
    text = _CAMEL_2.sub(r"\1 \2", text)
    text = _CAMEL_1.sub(r"\1 \2", text)
    text = _DIGITS.sub(r" \1 ", text)
    return [part.lower() for part in _NON_ALNUM.split(text) if part]


@lru_cache(maxsize=50_000)
def stem(word: str) -> str:
    word = word.lower()
    if word in CANONICAL:
        return CANONICAL[word]
    if len(word) <= 4:
        return word
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _translate(word: str) -> str:
    return ID_TO_EN.get(word, word)


def tokenize(text: str, keep_numbers: bool = False) -> list[str]:
    """Raw text -> list of normalised, stemmed tokens (order preserved, duplicates kept)."""
    tokens: list[str] = []
    for raw in split_identifier(text):
        if raw.isdigit():
            if keep_numbers:
                tokens.append(raw)
            continue
        word = _translate(raw)
        for piece in split_identifier(word):  # translations may be multi-word
            if piece in STOPWORDS or len(piece) < 2:
                continue
            stemmed = stem(piece)
            if stemmed in STOPWORDS:
                continue
            tokens.append(stemmed)
    return tokens


def readable_words(text: str) -> list[str]:
    """Identifier-split, translated, lower-case words (not stemmed) — used to build
    natural-language text for dense (transformer) embeddings."""
    out = []
    for raw in split_identifier(text):
        word = _translate(raw)
        if word in CODE_STOPWORDS and word not in {"order", "payment"}:
            continue
        out.append(word)
    return out


CONCEPT_GROUPS: list[set[str]] = [
    {stem(piece) for word in group for piece in split_identifier(word)} for group in CONCEPT_WORDS
]
_CONCEPT_INDEX: dict[str, set[str]] = {}
for _group in CONCEPT_GROUPS:
    for _token in _group:
        _CONCEPT_INDEX.setdefault(_token, set()).update(_group)


def related_tokens(token: str) -> set[str]:
    """Other stems from the same concept group (excluding the token itself)."""
    return _CONCEPT_INDEX.get(token, set()) - {token}


def expand_tokens(tokens: list[str]) -> list[str]:
    """Synonym expansion for queries. Returns only the *added* tokens."""
    seen = set(tokens)
    added: list[str] = []
    for token in tokens:
        for rel in sorted(related_tokens(token)):
            if rel not in seen:
                seen.add(rel)
                added.append(rel)
    return added
