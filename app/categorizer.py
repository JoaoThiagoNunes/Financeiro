from __future__ import annotations

import re
import unicodedata

STOPWORDS = {
    "de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "em", "no", "na",
    "para", "por", "com", "um", "uma", "uns", "umas", "ao", "à", "the", "of",
    "pagamento", "pagto", "compra", "pix", "ted", "doc", "loja", "ltda", "me",
}


def normalize(text: str) -> str:
    text = (text or "").strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9+& ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def tokens(text: str) -> list[str]:
    return [tok for tok in normalize(text).split() if tok and tok not in STOPWORDS and len(tok) > 2]


def categorize(conn, description: str, profile_id: int) -> dict:
    """Return best category suggestion for a description."""
    raw = description or ""
    norm = normalize(raw)
    if not norm:
        outros = _outros(conn, profile_id)
        return {
            "category_id": outros["id"] if outros else None,
            "category_name": outros["name"] if outros else "Outros",
            "confidence": 0.0,
            "matched_keyword": None,
            "auto": True,
        }

    rules = conn.execute(
        """
        SELECT r.keyword, r.weight, r.learned, c.id AS category_id, c.name AS category_name
        FROM category_rules r
        JOIN categories c ON c.id = r.category_id
        WHERE c.profile_id = ?
        """,
        (profile_id,),
    ).fetchall()

    best = None
    best_score = 0.0
    padded = f" {norm} "

    for rule in rules:
        keyword = normalize(rule["keyword"])
        if not keyword:
            continue
        score = 0.0
        if norm == keyword:
            score = 100 + rule["weight"] + (20 if rule["learned"] else 0)
        elif f" {keyword} " in padded or norm.startswith(keyword + " ") or norm.endswith(" " + keyword):
            score = 40 + rule["weight"] * 8 + (15 if rule["learned"] else 0) + min(len(keyword), 20)
        elif keyword in norm:
            score = 20 + rule["weight"] * 5 + (10 if rule["learned"] else 0) + min(len(keyword), 12)
        if score > best_score:
            best_score = score
            best = rule

    if best and best_score >= 20:
        confidence = min(0.99, best_score / 100)
        return {
            "category_id": best["category_id"],
            "category_name": best["category_name"],
            "confidence": round(confidence, 2),
            "matched_keyword": best["keyword"],
            "auto": True,
        }

    outros = _outros(conn, profile_id)
    return {
        "category_id": outros["id"] if outros else None,
        "category_name": outros["name"] if outros else "Outros",
        "confidence": 0.15,
        "matched_keyword": None,
        "auto": True,
    }


def learn_from_correction(conn, description: str, category_id: int) -> None:
    """Remember the description and strong tokens so future launches match."""
    if not category_id or not description:
        return
    norm = normalize(description)
    if not norm:
        return

    _upsert_rule(conn, category_id, norm, weight=8, learned=1)

    for tok in tokens(description):
        if len(tok) < 4:
            continue
        _upsert_rule(conn, category_id, tok, weight=4, learned=1)


def _upsert_rule(conn, category_id: int, keyword: str, weight: int, learned: int) -> None:
    keyword = normalize(keyword)
    if not keyword:
        return
    existing = conn.execute(
        "SELECT id, weight FROM category_rules WHERE category_id = ? AND keyword = ?",
        (category_id, keyword),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE category_rules SET weight = MAX(weight, ?), learned = 1 WHERE id = ?",
            (weight, existing["id"]),
        )
        return
    conn.execute(
        """
        INSERT INTO category_rules (category_id, keyword, weight, learned)
        VALUES (?, ?, ?, ?)
        """,
        (category_id, keyword, weight, learned),
    )


def _outros(conn, profile_id: int):
    row = conn.execute(
        "SELECT id, name FROM categories WHERE profile_id = ? AND name = 'Outros'",
        (profile_id,),
    ).fetchone()
    if row:
        return row
    return conn.execute(
        "SELECT id, name FROM categories WHERE profile_id = ? ORDER BY id LIMIT 1",
        (profile_id,),
    ).fetchone()
