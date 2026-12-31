from __future__ import annotations

import csv
import io
import unicodedata
import uuid
from calendar import monthrange
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.auth import (
    COOKIE_NAME,
    hash_password,
    new_session_token,
    session_expiry,
    utcnow,
    verify_password,
)
from app.categorizer import categorize, learn_from_correction
from app.db import get_db, init_db, rows_to_list
from app.seed import ensure_default_profiles, seed_profile

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

PAYMENT_METHODS = ["PIX", "Débito", "Crédito", "Dinheiro", "Boleto", "Transferência"]

app = FastAPI(title="Financeiro", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class SetupIn(BaseModel):
    password: str = Field(min_length=4)
    display_name: str = "Minhas finanças"
    monthly_budget: float = 0


class LoginIn(BaseModel):
    password: str


class ExpenseIn(BaseModel):
    description: str = Field(min_length=1)
    amount: float = Field(gt=0)
    date: str
    category_id: int | None = None
    payment_method: str = "PIX"
    notes: str = ""
    installments: int = Field(default=1, ge=1, le=48)
    learn: bool = True


class CategoryIn(BaseModel):
    name: str = Field(min_length=1)
    color: str = "#64748b"
    icon: str = "📦"
    monthly_budget: float = 0


class RuleIn(BaseModel):
    category_id: int
    keyword: str = Field(min_length=1)
    weight: int = Field(default=4, ge=1, le=10)


class RecurringIn(BaseModel):
    description: str = Field(min_length=1)
    amount: float = Field(gt=0)
    category_id: int | None = None
    payment_method: str = "PIX"
    day_of_month: int = Field(default=1, ge=1, le=28)
    notes: str = ""
    active: bool = True


class SettingsIn(BaseModel):
    display_name: str | None = None
    monthly_budget: float | None = None
    current_password: str | None = None
    new_password: str | None = None


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fold_text(value: str | None) -> str:
    normalized = unicodedata.normalize("NFD", value or "")
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn").lower()


def parse_iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Data inválida. Use AAAA-MM-DD.") from exc


def month_bounds(month: str) -> tuple[str, str]:
    try:
        year, mon = month.split("-")
        start = date(int(year), int(mon), 1)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Mês inválido. Use AAAA-MM.") from exc
    last = monthrange(start.year, start.month)[1]
    end = date(start.year, start.month, last)
    return start.isoformat(), end.isoformat()


def add_months(base: date, months: int) -> date:
    month_index = base.month - 1 + months
    year = base.year + month_index // 12
    month = month_index % 12 + 1
    day = min(base.day, monthrange(year, month)[1])
    return date(year, month, day)


def get_setting(conn, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO settings (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


def is_setup(conn) -> bool:
    return bool(get_setting(conn, "password_hash"))


def default_profile_id(conn) -> int:
    row = conn.execute(
        "SELECT id FROM profiles ORDER BY is_default DESC, id ASC LIMIT 1"
    ).fetchone()
    if not row:
        raise HTTPException(status_code=500, detail="Nenhum perfil disponível.")
    return int(row["id"])


def session_row(conn, request: Request):
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    row = conn.execute(
        "SELECT token, expires_at, active_profile_id FROM sessions WHERE token = ?",
        (token,),
    ).fetchone()
    if not row:
        return None
    try:
        expires = datetime.fromisoformat(row["expires_at"])
    except ValueError:
        return None
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < utcnow():
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        return None
    return row


def current_session(conn, request: Request) -> bool:
    return session_row(conn, request) is not None


def resolve_profile_id(conn, request: Request) -> int:
    row = session_row(conn, request)
    profile_id = row["active_profile_id"] if row else None
    if profile_id:
        exists = conn.execute("SELECT id FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        if exists:
            return int(profile_id)
    profile_id = default_profile_id(conn)
    if row:
        conn.execute(
            "UPDATE sessions SET active_profile_id = ? WHERE token = ?",
            (profile_id, row["token"]),
        )
    return profile_id


def require_auth(request: Request) -> None:
    with get_db() as conn:
        if not is_setup(conn):
            raise HTTPException(status_code=401, detail="setup_required")
        if not current_session(conn, request):
            raise HTTPException(status_code=401, detail="unauthorized")


def require_profile(request: Request) -> int:
    with get_db() as conn:
        if not is_setup(conn):
            raise HTTPException(status_code=401, detail="setup_required")
        if not current_session(conn, request):
            raise HTTPException(status_code=401, detail="unauthorized")
        return resolve_profile_id(conn, request)


def expense_query() -> str:
    return """
        SELECT e.*, c.name AS category_name, c.color AS category_color, c.icon AS category_icon
        FROM expenses e
        LEFT JOIN categories c ON c.id = e.category_id
    """


SORT_SQL = {
    "date_desc": "e.date DESC, e.id DESC",
    "date_asc": "e.date ASC, e.id ASC",
    "amount_desc": "e.amount DESC, e.id DESC",
    "amount_asc": "e.amount ASC, e.id ASC",
    "name_asc": "e.description COLLATE NOCASE ASC, e.id DESC",
}


def expense_filters(
    profile_id: int,
    month: str | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    start: str | None = None,
    end: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
) -> tuple[str, list[Any]]:
    clauses = ["e.profile_id = ?"]
    params: list[Any] = [profile_id]
    if start or end:
        if start:
            clauses.append("e.date >= ?")
            params.append(parse_iso_date(start).isoformat())
        if end:
            clauses.append("e.date <= ?")
            params.append(parse_iso_date(end).isoformat())
    elif month:
        m_start, m_end = month_bounds(month)
        clauses.append("e.date BETWEEN ? AND ?")
        params.extend([m_start, m_end])
    if category_id:
        clauses.append("e.category_id = ?")
        params.append(category_id)
    if payment_method:
        clauses.append("e.payment_method = ?")
        params.append(payment_method)
    if min_amount is not None:
        clauses.append("e.amount >= ?")
        params.append(min_amount)
    if max_amount is not None:
        clauses.append("e.amount <= ?")
        params.append(max_amount)
    return " AND ".join(clauses), params


def matches_query(row: dict[str, Any] | Any, q: str | None) -> bool:
    if not q or not q.strip():
        return True
    needle = fold_text(q)
    haystack = " ".join(
        [
            str(row["description"] or ""),
            str(row["notes"] or ""),
            str(row["category_name"] or ""),
        ]
    )
    return needle in fold_text(haystack)


def serialize_expense(row) -> dict[str, Any]:
    data = dict(row)
    data["auto_categorized"] = bool(data.get("auto_categorized"))
    return data


def profile_payload(conn, profile_id: int) -> dict:
    profile = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    profiles = rows_to_list(
        conn.execute("SELECT * FROM profiles ORDER BY is_default DESC, id ASC").fetchall()
    )
    return {
        "profile": dict(profile) if profile else None,
        "profiles": profiles,
    }


def apply_due_recurring(conn) -> int:
    today = date.today()
    current_month = today.strftime("%Y-%m")
    created = 0
    items = conn.execute("SELECT * FROM recurring WHERE active = 1").fetchall()
    for item in items:
        if item["last_generated_month"] == current_month:
            continue
        if today.day < item["day_of_month"]:
            continue
        launch_date = date(today.year, today.month, item["day_of_month"]).isoformat()
        stamp = now_iso()
        conn.execute(
            """
            INSERT INTO expenses (
                profile_id, description, amount, date, category_id, payment_method, notes,
                auto_categorized, recurring_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (
                item["profile_id"],
                item["description"],
                item["amount"],
                launch_date,
                item["category_id"],
                item["payment_method"],
                item["notes"],
                item["id"],
                stamp,
                stamp,
            ),
        )
        conn.execute(
            "UPDATE recurring SET last_generated_month = ? WHERE id = ?",
            (current_month, item["id"]),
        )
        created += 1
    return created


def start_session(conn, response: Response) -> None:
    token = new_session_token()
    profile_id = default_profile_id(conn)
    conn.execute(
        "INSERT INTO sessions (token, created_at, expires_at, active_profile_id) VALUES (?, ?, ?, ?)",
        (token, now_iso(), session_expiry(), profile_id),
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    with get_db() as conn:
        ensure_default_profiles(conn)
        apply_due_recurring(conn)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "financeiro"}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(TEMPLATES_DIR / "index.html")


@app.get("/api/auth/status")
def auth_status(request: Request) -> dict:
    with get_db() as conn:
        setup = is_setup(conn)
        authenticated = setup and current_session(conn, request)
        return {
            "setup_required": not setup,
            "authenticated": authenticated,
            "display_name": get_setting(conn, "display_name", "Minhas finanças"),
        }


@app.post("/api/auth/setup")
def auth_setup(payload: SetupIn, response: Response) -> dict:
    with get_db() as conn:
        if is_setup(conn):
            raise HTTPException(status_code=400, detail="O sistema já foi configurado.")
        if len(payload.password.strip()) < 4:
            raise HTTPException(status_code=400, detail="A senha precisa ter pelo menos 4 caracteres.")
        ensure_default_profiles(conn)
        set_setting(conn, "password_hash", hash_password(payload.password.strip()))
        set_setting(conn, "display_name", payload.display_name.strip() or "Minhas finanças")
        pessoal = conn.execute("SELECT id FROM profiles WHERE name = 'Pessoal'").fetchone()
        if pessoal:
            conn.execute(
                "UPDATE profiles SET monthly_budget = ? WHERE id = ?",
                (max(payload.monthly_budget, 0), pessoal["id"]),
            )
        start_session(conn, response)
    return {"ok": True}


@app.post("/api/auth/login")
def auth_login(payload: LoginIn, response: Response) -> dict:
    with get_db() as conn:
        stored = get_setting(conn, "password_hash")
        if not stored:
            raise HTTPException(status_code=400, detail="setup_required")
        if not verify_password(payload.password, stored):
            raise HTTPException(status_code=401, detail="Senha incorreta.")
        start_session(conn, response)
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        with get_db() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@app.get("/api/profiles")
def list_profiles(request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        return profile_payload(conn, profile_id)


@app.post("/api/profiles")
def create_profile(payload: ProfileIn, request: Request) -> dict:
    require_auth(request)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Informe o nome do perfil.")
    with get_db() as conn:
        exists = conn.execute("SELECT id FROM profiles WHERE lower(name) = lower(?)", (name,)).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="Já existe um perfil com esse nome.")
        cur = conn.execute(
            """
            INSERT INTO profiles (name, kind, monthly_budget, is_default, created_at)
            VALUES (?, 'custom', 0, 0, ?)
            """,
            (name, now_iso()),
        )
        seed_profile(conn, cur.lastrowid)
        token = request.cookies.get(COOKIE_NAME)
        if token:
            conn.execute(
                "UPDATE sessions SET active_profile_id = ? WHERE token = ?",
                (cur.lastrowid, token),
            )
        return profile_payload(conn, cur.lastrowid)


@app.post("/api/profiles/{profile_id}/activate")
def activate_profile(profile_id: int, request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        profile = conn.execute("SELECT id FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        if not profile:
            raise HTTPException(status_code=404, detail="Perfil não encontrado.")
        token = request.cookies.get(COOKIE_NAME)
        conn.execute(
            "UPDATE sessions SET active_profile_id = ? WHERE token = ?",
            (profile_id, token),
        )
        return profile_payload(conn, profile_id)


@app.get("/api/meta")
def meta(request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        apply_due_recurring(conn)
        profile = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        categories = rows_to_list(
            conn.execute(
                "SELECT * FROM categories WHERE profile_id = ? ORDER BY name",
                (profile_id,),
            ).fetchall()
        )
        profiles = rows_to_list(
            conn.execute("SELECT * FROM profiles ORDER BY is_default DESC, id ASC").fetchall()
        )
        return {
            "display_name": get_setting(conn, "display_name", "Minhas finanças"),
            "monthly_budget": float(profile["monthly_budget"] or 0),
            "payment_methods": PAYMENT_METHODS,
            "categories": categories,
            "profiles": profiles,
            "profile": dict(profile),
            "today": date.today().isoformat(),
            "current_month": date.today().strftime("%Y-%m"),
        }


@app.get("/api/categorize")
def api_categorize(request: Request, description: str = Query(default="")) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        return categorize(conn, description, profile_id)


@app.get("/api/dashboard")
def dashboard(request: Request, month: str | None = None) -> dict:
    profile_id = require_profile(request)
    month = month or date.today().strftime("%Y-%m")
    start, end = month_bounds(month)
    year, mon = [int(x) for x in month.split("-")]
    prev_date = add_months(date(year, mon, 1), -1)
    prev_month = prev_date.strftime("%Y-%m")
    prev_start, prev_end = month_bounds(prev_month)

    with get_db() as conn:
        apply_due_recurring(conn)
        profile = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        monthly_budget = float(profile["monthly_budget"] or 0)

        total = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS n
            FROM expenses WHERE profile_id = ? AND date BETWEEN ? AND ?
            """,
            (profile_id, start, end),
        ).fetchone()
        prev_total = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total
            FROM expenses WHERE profile_id = ? AND date BETWEEN ? AND ?
            """,
            (profile_id, prev_start, prev_end),
        ).fetchone()["total"]

        by_category = rows_to_list(
            conn.execute(
                """
                SELECT c.id, c.name, c.color, c.icon, c.monthly_budget,
                       COALESCE(SUM(e.amount), 0) AS total,
                       COUNT(e.id) AS count
                FROM categories c
                LEFT JOIN expenses e
                  ON e.category_id = c.id AND e.profile_id = ? AND e.date BETWEEN ? AND ?
                WHERE c.profile_id = ?
                GROUP BY c.id
                HAVING total > 0
                ORDER BY total DESC
                """,
                (profile_id, start, end, profile_id),
            ).fetchall()
        )

        by_payment = rows_to_list(
            conn.execute(
                """
                SELECT payment_method, COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count
                FROM expenses
                WHERE profile_id = ? AND date BETWEEN ? AND ?
                GROUP BY payment_method
                ORDER BY total DESC
                """,
                (profile_id, start, end),
            ).fetchall()
        )

        daily = rows_to_list(
            conn.execute(
                """
                SELECT date, COALESCE(SUM(amount), 0) AS total
                FROM expenses
                WHERE profile_id = ? AND date BETWEEN ? AND ?
                GROUP BY date
                ORDER BY date
                """,
                (profile_id, start, end),
            ).fetchall()
        )

        evolution = []
        cursor = date(year, mon, 1)
        for i in range(5, -1, -1):
            point = add_months(cursor, -i)
            p_start, p_end = month_bounds(point.strftime("%Y-%m"))
            value = conn.execute(
                """
                SELECT COALESCE(SUM(amount), 0) AS total
                FROM expenses WHERE profile_id = ? AND date BETWEEN ? AND ?
                """,
                (profile_id, p_start, p_end),
            ).fetchone()["total"]
            evolution.append({"month": point.strftime("%Y-%m"), "total": value})

        recent = [
            serialize_expense(row)
            for row in conn.execute(
                expense_query()
                + " WHERE e.profile_id = ? AND e.date BETWEEN ? AND ? ORDER BY e.date DESC, e.id DESC LIMIT 8",
                (profile_id, start, end),
            ).fetchall()
        ]

        top = [
            serialize_expense(row)
            for row in conn.execute(
                expense_query()
                + " WHERE e.profile_id = ? AND e.date BETWEEN ? AND ? ORDER BY e.amount DESC, e.id DESC LIMIT 5",
                (profile_id, start, end),
            ).fetchall()
        ]

        days_in_month = monthrange(year, mon)[1]
        today = date.today()
        elapsed = today.day if today.strftime("%Y-%m") == month else days_in_month
        elapsed = max(elapsed, 1)
        total_amount = float(total["total"] or 0)
        prev_amount = float(prev_total or 0)
        variation = None
        if prev_amount > 0:
            variation = round(((total_amount - prev_amount) / prev_amount) * 100, 1)

        alerts = []
        if monthly_budget > 0 and total_amount > monthly_budget:
            alerts.append(
                {
                    "type": "budget",
                    "message": "O gasto do mês ultrapassou o orçamento geral.",
                }
            )
        for cat in by_category:
            budget = float(cat["monthly_budget"] or 0)
            if budget > 0 and float(cat["total"]) > budget:
                alerts.append(
                    {
                        "type": "category",
                        "message": f"{cat['name']} passou do orçamento da categoria.",
                    }
                )

        biggest = by_category[0] if by_category else None
        return {
            "month": month,
            "profile_id": profile_id,
            "profile_name": profile["name"],
            "total": total_amount,
            "count": total["n"],
            "previous_total": prev_amount,
            "variation": variation,
            "daily_average": round(total_amount / elapsed, 2),
            "monthly_budget": monthly_budget,
            "budget_remaining": round(monthly_budget - total_amount, 2) if monthly_budget else None,
            "biggest_category": biggest,
            "by_category": by_category,
            "by_payment": by_payment,
            "daily": daily,
            "evolution": evolution,
            "recent": recent,
            "top": top,
            "alerts": alerts,
        }


@app.get("/api/expenses")
def list_expenses(
    request: Request,
    month: str | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    q: str | None = None,
    start: str | None = None,
    end: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    sort: str = "date_desc",
) -> dict:
    profile_id = require_profile(request)
    where, params = expense_filters(
        profile_id, month, category_id, payment_method, start, end, min_amount, max_amount
    )
    order = SORT_SQL.get(sort, SORT_SQL["date_desc"])
    with get_db() as conn:
        rows = conn.execute(
            expense_query() + f" WHERE {where} ORDER BY {order}",
            params,
        ).fetchall()
        items = [serialize_expense(row) for row in rows if matches_query(row, q)]
        total = sum(float(item["amount"]) for item in items)
        return {"items": items, "total": total, "count": len(items)}


@app.post("/api/expenses")
def create_expense(payload: ExpenseIn, request: Request) -> dict:
    profile_id = require_profile(request)
    launch_date = parse_iso_date(payload.date)
    description = payload.description.strip()
    if not description:
        raise HTTPException(status_code=400, detail="Informe a descrição.")
    method = payload.payment_method if payload.payment_method in PAYMENT_METHODS else "PIX"

    with get_db() as conn:
        suggestion = categorize(conn, description, profile_id)
        category_id = payload.category_id or suggestion["category_id"]
        if category_id:
            owned = conn.execute(
                "SELECT id FROM categories WHERE id = ? AND profile_id = ?",
                (category_id, profile_id),
            ).fetchone()
            if not owned:
                raise HTTPException(status_code=400, detail="Categoria inválida para este perfil.")
        auto = payload.category_id is None or payload.category_id == suggestion["category_id"]
        if payload.category_id and payload.category_id != suggestion["category_id"] and payload.learn:
            learn_from_correction(conn, description, payload.category_id)
            auto = False
        elif payload.learn and category_id:
            learn_from_correction(conn, description, category_id)

        created_ids = []
        stamp = now_iso()
        installments = payload.installments if method == "Crédito" else 1
        group = str(uuid.uuid4()) if installments > 1 else None
        parcel_amount = round(payload.amount / installments, 2)
        remainder = round(payload.amount - parcel_amount * (installments - 1), 2)

        for index in range(installments):
            parcel_date = add_months(launch_date, index).isoformat()
            amount = remainder if index == installments - 1 else parcel_amount
            label = description if installments == 1 else f"{description} ({index + 1}/{installments})"
            cur = conn.execute(
                """
                INSERT INTO expenses (
                    profile_id, description, amount, date, category_id, payment_method, notes,
                    auto_categorized, installment_group, installment_index, installment_total,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile_id,
                    label,
                    amount,
                    parcel_date,
                    category_id,
                    method,
                    payload.notes.strip(),
                    1 if auto else 0,
                    group,
                    index + 1 if installments > 1 else None,
                    installments if installments > 1 else None,
                    stamp,
                    stamp,
                ),
            )
            created_ids.append(cur.lastrowid)

        rows = conn.execute(
            expense_query() + f" WHERE e.id IN ({','.join('?' * len(created_ids))}) ORDER BY e.id",
            created_ids,
        ).fetchall()
        return {"items": [serialize_expense(row) for row in rows], "suggestion": suggestion}


@app.put("/api/expenses/{expense_id}")
def update_expense(expense_id: int, payload: ExpenseIn, request: Request) -> dict:
    profile_id = require_profile(request)
    launch_date = parse_iso_date(payload.date)
    description = payload.description.strip()
    method = payload.payment_method if payload.payment_method in PAYMENT_METHODS else "PIX"

    with get_db() as conn:
        current = conn.execute(
            "SELECT * FROM expenses WHERE id = ? AND profile_id = ?",
            (expense_id, profile_id),
        ).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Despesa não encontrada.")
        suggestion = categorize(conn, description, profile_id)
        category_id = payload.category_id or suggestion["category_id"]
        auto = category_id == suggestion["category_id"]
        if payload.learn and category_id:
            learn_from_correction(conn, description, category_id)
        conn.execute(
            """
            UPDATE expenses
            SET description = ?, amount = ?, date = ?, category_id = ?, payment_method = ?,
                notes = ?, auto_categorized = ?, updated_at = ?
            WHERE id = ? AND profile_id = ?
            """,
            (
                description,
                payload.amount,
                launch_date.isoformat(),
                category_id,
                method,
                payload.notes.strip(),
                1 if auto else 0,
                now_iso(),
                expense_id,
                profile_id,
            ),
        )
        row = conn.execute(expense_query() + " WHERE e.id = ?", (expense_id,)).fetchone()
        return serialize_expense(row)


@app.delete("/api/expenses/{expense_id}")
def delete_expense(expense_id: int, request: Request, group: bool = False) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        current = conn.execute(
            "SELECT * FROM expenses WHERE id = ? AND profile_id = ?",
            (expense_id, profile_id),
        ).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Despesa não encontrada.")
        if group and current["installment_group"]:
            conn.execute(
                "DELETE FROM expenses WHERE installment_group = ? AND profile_id = ?",
                (current["installment_group"], profile_id),
            )
        else:
            conn.execute(
                "DELETE FROM expenses WHERE id = ? AND profile_id = ?",
                (expense_id, profile_id),
            )
        return {"ok": True}


@app.get("/api/categories")
def list_categories(request: Request) -> list[dict]:
    profile_id = require_profile(request)
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM categories WHERE profile_id = ? ORDER BY name",
                (profile_id,),
            ).fetchall()
        )


@app.post("/api/categories")
def create_category(payload: CategoryIn, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO categories (profile_id, name, color, icon, monthly_budget, is_system)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (
                    profile_id,
                    payload.name.strip(),
                    payload.color,
                    payload.icon,
                    max(payload.monthly_budget, 0),
                ),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Já existe uma categoria com esse nome.") from exc
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.put("/api/categories/{category_id}")
def update_category(category_id: int, payload: CategoryIn, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        current = conn.execute(
            "SELECT * FROM categories WHERE id = ? AND profile_id = ?",
            (category_id, profile_id),
        ).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Categoria não encontrada.")
        try:
            conn.execute(
                """
                UPDATE categories
                SET name = ?, color = ?, icon = ?, monthly_budget = ?
                WHERE id = ? AND profile_id = ?
                """,
                (
                    payload.name.strip(),
                    payload.color,
                    payload.icon,
                    max(payload.monthly_budget, 0),
                    category_id,
                    profile_id,
                ),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Já existe uma categoria com esse nome.") from exc
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        return dict(row)


@app.delete("/api/categories/{category_id}")
def delete_category(category_id: int, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        current = conn.execute(
            "SELECT * FROM categories WHERE id = ? AND profile_id = ?",
            (category_id, profile_id),
        ).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Categoria não encontrada.")
        if current["name"] == "Outros":
            raise HTTPException(status_code=400, detail="A categoria Outros não pode ser removida.")
        outros = conn.execute(
            "SELECT id FROM categories WHERE profile_id = ? AND name = 'Outros'",
            (profile_id,),
        ).fetchone()
        if outros:
            conn.execute(
                "UPDATE expenses SET category_id = ? WHERE category_id = ? AND profile_id = ?",
                (outros["id"], category_id, profile_id),
            )
            conn.execute(
                "UPDATE recurring SET category_id = ? WHERE category_id = ? AND profile_id = ?",
                (outros["id"], category_id, profile_id),
            )
        conn.execute(
            "DELETE FROM categories WHERE id = ? AND profile_id = ?",
            (category_id, profile_id),
        )
        return {"ok": True}


@app.get("/api/rules")
def list_rules(request: Request, category_id: int | None = None) -> list[dict]:
    profile_id = require_profile(request)
    with get_db() as conn:
        if category_id:
            rows = conn.execute(
                """
                SELECT r.*, c.name AS category_name
                FROM category_rules r
                JOIN categories c ON c.id = r.category_id
                WHERE r.category_id = ? AND c.profile_id = ?
                ORDER BY r.learned DESC, r.weight DESC, r.keyword
                """,
                (category_id, profile_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.*, c.name AS category_name
                FROM category_rules r
                JOIN categories c ON c.id = r.category_id
                WHERE c.profile_id = ?
                ORDER BY c.name, r.learned DESC, r.keyword
                """,
                (profile_id,),
            ).fetchall()
        return rows_to_list(rows)


@app.post("/api/rules")
def create_rule(payload: RuleIn, request: Request) -> dict:
    profile_id = require_profile(request)
    keyword = payload.keyword.strip().lower()
    with get_db() as conn:
        category = conn.execute(
            "SELECT id FROM categories WHERE id = ? AND profile_id = ?",
            (payload.category_id, profile_id),
        ).fetchone()
        if not category:
            raise HTTPException(status_code=404, detail="Categoria não encontrada.")
        try:
            cur = conn.execute(
                """
                INSERT INTO category_rules (category_id, keyword, weight, learned)
                VALUES (?, ?, ?, 1)
                """,
                (payload.category_id, keyword, payload.weight),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Essa palavra-chave já existe nesta categoria.") from exc
        row = conn.execute("SELECT * FROM category_rules WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.delete("/api/rules/{rule_id}")
def delete_rule(rule_id: int, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT r.id FROM category_rules r
            JOIN categories c ON c.id = r.category_id
            WHERE r.id = ? AND c.profile_id = ?
            """,
            (rule_id, profile_id),
        ).fetchone()
        if row:
            conn.execute("DELETE FROM category_rules WHERE id = ?", (rule_id,))
        return {"ok": True}


@app.get("/api/recurring")
def list_recurring(request: Request) -> list[dict]:
    profile_id = require_profile(request)
    with get_db() as conn:
        apply_due_recurring(conn)
        rows = conn.execute(
            """
            SELECT r.*, c.name AS category_name, c.color AS category_color, c.icon AS category_icon
            FROM recurring r
            LEFT JOIN categories c ON c.id = r.category_id
            WHERE r.profile_id = ?
            ORDER BY r.active DESC, r.day_of_month, r.description
            """,
            (profile_id,),
        ).fetchall()
        return rows_to_list(rows)


@app.post("/api/recurring")
def create_recurring(payload: RecurringIn, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        category_id = payload.category_id
        if not category_id:
            category_id = categorize(conn, payload.description, profile_id)["category_id"]
        elif payload.description:
            learn_from_correction(conn, payload.description, category_id)
        cur = conn.execute(
            """
            INSERT INTO recurring (
                profile_id, description, amount, category_id, payment_method, day_of_month,
                notes, active, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile_id,
                payload.description.strip(),
                payload.amount,
                category_id,
                payload.payment_method if payload.payment_method in PAYMENT_METHODS else "PIX",
                payload.day_of_month,
                payload.notes.strip(),
                1 if payload.active else 0,
                now_iso(),
            ),
        )
        apply_due_recurring(conn)
        row = conn.execute("SELECT * FROM recurring WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.put("/api/recurring/{recurring_id}")
def update_recurring(recurring_id: int, payload: RecurringIn, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        current = conn.execute(
            "SELECT * FROM recurring WHERE id = ? AND profile_id = ?",
            (recurring_id, profile_id),
        ).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Recorrência não encontrada.")
        conn.execute(
            """
            UPDATE recurring
            SET description = ?, amount = ?, category_id = ?, payment_method = ?,
                day_of_month = ?, notes = ?, active = ?
            WHERE id = ? AND profile_id = ?
            """,
            (
                payload.description.strip(),
                payload.amount,
                payload.category_id,
                payload.payment_method if payload.payment_method in PAYMENT_METHODS else "PIX",
                payload.day_of_month,
                payload.notes.strip(),
                1 if payload.active else 0,
                recurring_id,
                profile_id,
            ),
        )
        row = conn.execute("SELECT * FROM recurring WHERE id = ?", (recurring_id,)).fetchone()
        return dict(row)


@app.delete("/api/recurring/{recurring_id}")
def delete_recurring(recurring_id: int, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        conn.execute(
            "DELETE FROM recurring WHERE id = ? AND profile_id = ?",
            (recurring_id, profile_id),
        )
        return {"ok": True}


@app.post("/api/recurring/apply")
def apply_recurring(request: Request) -> dict:
    require_profile(request)
    with get_db() as conn:
        created = apply_due_recurring(conn)
        return {"created": created}


@app.put("/api/settings")
def update_settings(payload: SettingsIn, request: Request) -> dict:
    profile_id = require_profile(request)
    with get_db() as conn:
        if payload.display_name is not None:
            set_setting(conn, "display_name", payload.display_name.strip() or "Minhas finanças")
        if payload.monthly_budget is not None:
            conn.execute(
                "UPDATE profiles SET monthly_budget = ? WHERE id = ?",
                (max(payload.monthly_budget, 0), profile_id),
            )
        if payload.new_password:
            stored = get_setting(conn, "password_hash")
            if not payload.current_password or not stored or not verify_password(payload.current_password, stored):
                raise HTTPException(status_code=400, detail="Senha atual incorreta.")
            if len(payload.new_password.strip()) < 4:
                raise HTTPException(status_code=400, detail="A nova senha precisa ter pelo menos 4 caracteres.")
            set_setting(conn, "password_hash", hash_password(payload.new_password.strip()))
        profile = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        return {
            "display_name": get_setting(conn, "display_name", "Minhas finanças"),
            "monthly_budget": float(profile["monthly_budget"] or 0),
            "profile": dict(profile),
        }


@app.get("/api/export.csv")
def export_csv(
    request: Request,
    month: str | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    q: str | None = None,
    start: str | None = None,
    end: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    sort: str = "date_asc",
):
    profile_id = require_profile(request)
    where, params = expense_filters(
        profile_id, month, category_id, payment_method, start, end, min_amount, max_amount
    )
    order = SORT_SQL.get(sort, SORT_SQL["date_asc"])
    with get_db() as conn:
        profile = conn.execute("SELECT name FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        rows = [row for row in conn.execute(
            expense_query() + f" WHERE {where} ORDER BY {order}",
            params,
        ).fetchall() if matches_query(row, q)]

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["data", "descricao", "valor", "categoria", "pagamento", "observacoes"])
    for row in rows:
        writer.writerow(
            [
                row["date"],
                row["description"],
                f"{row['amount']:.2f}",
                row["category_name"] or "",
                row["payment_method"],
                row["notes"],
            ]
        )
    buffer.seek(0)
    slug = (profile["name"] if profile else "perfil").lower().replace(" ", "-")
    filename = f"despesas-{slug}-{month or 'todas'}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/backup")
def backup_db(request: Request):
    require_auth(request)
    from app.db import DB_PATH

    if not DB_PATH.exists():
        raise HTTPException(status_code=404, detail="Banco ainda não foi criado.")
    return FileResponse(DB_PATH, filename="financeiro.db", media_type="application/octet-stream")


@app.exception_handler(HTTPException)
async def http_error(_, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
