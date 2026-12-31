from __future__ import annotations

import csv
import io
import os
import uuid
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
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
from app.seed import seed_if_empty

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


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def current_session(conn, request: Request) -> bool:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return False
    row = conn.execute(
        "SELECT expires_at FROM sessions WHERE token = ?",
        (token,),
    ).fetchone()
    if not row:
        return False
    try:
        expires = datetime.fromisoformat(row["expires_at"])
    except ValueError:
        return False
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < utcnow():
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        return False
    return True


def require_auth(request: Request) -> None:
    with get_db() as conn:
        if not is_setup(conn):
            raise HTTPException(status_code=401, detail="setup_required")
        if not current_session(conn, request):
            raise HTTPException(status_code=401, detail="unauthorized")


def expense_query() -> str:
    return """
        SELECT e.*, c.name AS category_name, c.color AS category_color, c.icon AS category_icon
        FROM expenses e
        LEFT JOIN categories c ON c.id = e.category_id
    """


def serialize_expense(row) -> dict[str, Any]:
    data = dict(row)
    data["auto_categorized"] = bool(data.get("auto_categorized"))
    return data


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
                description, amount, date, category_id, payment_method, notes,
                auto_categorized, recurring_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (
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


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    with get_db() as conn:
        seed_if_empty(conn)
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
        set_setting(conn, "password_hash", hash_password(payload.password.strip()))
        set_setting(conn, "display_name", payload.display_name.strip() or "Minhas finanças")
        set_setting(conn, "monthly_budget", str(max(payload.monthly_budget, 0)))
        token = new_session_token()
        conn.execute(
            "INSERT INTO sessions (token, created_at, expires_at) VALUES (?, ?, ?)",
            (token, now_iso(), session_expiry()),
        )
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return {"ok": True}


@app.post("/api/auth/login")
def auth_login(payload: LoginIn, response: Response) -> dict:
    with get_db() as conn:
        stored = get_setting(conn, "password_hash")
        if not stored:
            raise HTTPException(status_code=400, detail="setup_required")
        if not verify_password(payload.password, stored):
            raise HTTPException(status_code=401, detail="Senha incorreta.")
        token = new_session_token()
        conn.execute(
            "INSERT INTO sessions (token, created_at, expires_at) VALUES (?, ?, ?)",
            (token, now_iso(), session_expiry()),
        )
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        with get_db() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@app.get("/api/meta")
def meta(request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        apply_due_recurring(conn)
        categories = rows_to_list(
            conn.execute("SELECT * FROM categories ORDER BY name").fetchall()
        )
        return {
            "display_name": get_setting(conn, "display_name", "Minhas finanças"),
            "monthly_budget": float(get_setting(conn, "monthly_budget", "0") or 0),
            "payment_methods": PAYMENT_METHODS,
            "categories": categories,
            "today": date.today().isoformat(),
            "current_month": date.today().strftime("%Y-%m"),
        }


@app.get("/api/categorize")
def api_categorize(request: Request, description: str = Query(default="")) -> dict:
    require_auth(request)
    with get_db() as conn:
        return categorize(conn, description)


@app.get("/api/dashboard")
def dashboard(request: Request, month: str | None = None) -> dict:
    require_auth(request)
    month = month or date.today().strftime("%Y-%m")
    start, end = month_bounds(month)
    year, mon = [int(x) for x in month.split("-")]
    prev_date = add_months(date(year, mon, 1), -1)
    prev_month = prev_date.strftime("%Y-%m")
    prev_start, prev_end = month_bounds(prev_month)

    with get_db() as conn:
        apply_due_recurring(conn)
        monthly_budget = float(get_setting(conn, "monthly_budget", "0") or 0)

        total = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS n FROM expenses WHERE date BETWEEN ? AND ?",
            (start, end),
        ).fetchone()
        prev_total = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE date BETWEEN ? AND ?",
            (prev_start, prev_end),
        ).fetchone()["total"]

        by_category = rows_to_list(
            conn.execute(
                """
                SELECT c.id, c.name, c.color, c.icon, c.monthly_budget,
                       COALESCE(SUM(e.amount), 0) AS total,
                       COUNT(e.id) AS count
                FROM categories c
                LEFT JOIN expenses e
                  ON e.category_id = c.id AND e.date BETWEEN ? AND ?
                GROUP BY c.id
                HAVING total > 0
                ORDER BY total DESC
                """,
                (start, end),
            ).fetchall()
        )

        by_payment = rows_to_list(
            conn.execute(
                """
                SELECT payment_method, COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count
                FROM expenses
                WHERE date BETWEEN ? AND ?
                GROUP BY payment_method
                ORDER BY total DESC
                """,
                (start, end),
            ).fetchall()
        )

        daily = rows_to_list(
            conn.execute(
                """
                SELECT date, COALESCE(SUM(amount), 0) AS total
                FROM expenses
                WHERE date BETWEEN ? AND ?
                GROUP BY date
                ORDER BY date
                """,
                (start, end),
            ).fetchall()
        )

        evolution = []
        cursor = date(year, mon, 1)
        for i in range(5, -1, -1):
            point = add_months(cursor, -i)
            p_start, p_end = month_bounds(point.strftime("%Y-%m"))
            value = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE date BETWEEN ? AND ?",
                (p_start, p_end),
            ).fetchone()["total"]
            evolution.append({"month": point.strftime("%Y-%m"), "total": value})

        recent = [
            serialize_expense(row)
            for row in conn.execute(
                expense_query() + " WHERE e.date BETWEEN ? AND ? ORDER BY e.date DESC, e.id DESC LIMIT 8",
                (start, end),
            ).fetchall()
        ]

        top = [
            serialize_expense(row)
            for row in conn.execute(
                expense_query() + " WHERE e.date BETWEEN ? AND ? ORDER BY e.amount DESC, e.id DESC LIMIT 5",
                (start, end),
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
) -> dict:
    require_auth(request)
    clauses = ["1=1"]
    params: list[Any] = []
    if month:
        m_start, m_end = month_bounds(month)
        clauses.append("e.date BETWEEN ? AND ?")
        params.extend([m_start, m_end])
    if start:
        clauses.append("e.date >= ?")
        params.append(parse_iso_date(start).isoformat())
    if end:
        clauses.append("e.date <= ?")
        params.append(parse_iso_date(end).isoformat())
    if category_id:
        clauses.append("e.category_id = ?")
        params.append(category_id)
    if payment_method:
        clauses.append("e.payment_method = ?")
        params.append(payment_method)
    if q:
        clauses.append("(e.description LIKE ? OR e.notes LIKE ?)")
        like = f"%{q.strip()}%"
        params.extend([like, like])

    where = " AND ".join(clauses)
    with get_db() as conn:
        rows = conn.execute(
            expense_query() + f" WHERE {where} ORDER BY e.date DESC, e.id DESC",
            params,
        ).fetchall()
        items = [serialize_expense(row) for row in rows]
        total = sum(float(item["amount"]) for item in items)
        return {"items": items, "total": total, "count": len(items)}


@app.post("/api/expenses")
def create_expense(payload: ExpenseIn, request: Request) -> dict:
    require_auth(request)
    launch_date = parse_iso_date(payload.date)
    description = payload.description.strip()
    if not description:
        raise HTTPException(status_code=400, detail="Informe a descrição.")
    method = payload.payment_method if payload.payment_method in PAYMENT_METHODS else "PIX"

    with get_db() as conn:
        suggestion = categorize(conn, description)
        category_id = payload.category_id or suggestion["category_id"]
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
                    description, amount, date, category_id, payment_method, notes,
                    auto_categorized, installment_group, installment_index, installment_total,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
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
    require_auth(request)
    launch_date = parse_iso_date(payload.date)
    description = payload.description.strip()
    method = payload.payment_method if payload.payment_method in PAYMENT_METHODS else "PIX"

    with get_db() as conn:
        current = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Despesa não encontrada.")
        suggestion = categorize(conn, description)
        category_id = payload.category_id or suggestion["category_id"]
        auto = category_id == suggestion["category_id"]
        if payload.learn and category_id:
            learn_from_correction(conn, description, category_id)
        conn.execute(
            """
            UPDATE expenses
            SET description = ?, amount = ?, date = ?, category_id = ?, payment_method = ?,
                notes = ?, auto_categorized = ?, updated_at = ?
            WHERE id = ?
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
            ),
        )
        row = conn.execute(expense_query() + " WHERE e.id = ?", (expense_id,)).fetchone()
        return serialize_expense(row)


@app.delete("/api/expenses/{expense_id}")
def delete_expense(expense_id: int, request: Request, group: bool = False) -> dict:
    require_auth(request)
    with get_db() as conn:
        current = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Despesa não encontrada.")
        if group and current["installment_group"]:
            conn.execute(
                "DELETE FROM expenses WHERE installment_group = ?",
                (current["installment_group"],),
            )
        else:
            conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        return {"ok": True}


@app.get("/api/categories")
def list_categories(request: Request) -> list[dict]:
    require_auth(request)
    with get_db() as conn:
        return rows_to_list(conn.execute("SELECT * FROM categories ORDER BY name").fetchall())


@app.post("/api/categories")
def create_category(payload: CategoryIn, request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO categories (name, color, icon, monthly_budget, is_system)
                VALUES (?, ?, ?, ?, 0)
                """,
                (payload.name.strip(), payload.color, payload.icon, max(payload.monthly_budget, 0)),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Já existe uma categoria com esse nome.") from exc
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.put("/api/categories/{category_id}")
def update_category(category_id: int, payload: CategoryIn, request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        current = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Categoria não encontrada.")
        try:
            conn.execute(
                """
                UPDATE categories
                SET name = ?, color = ?, icon = ?, monthly_budget = ?
                WHERE id = ?
                """,
                (
                    payload.name.strip(),
                    payload.color,
                    payload.icon,
                    max(payload.monthly_budget, 0),
                    category_id,
                ),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Já existe uma categoria com esse nome.") from exc
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        return dict(row)


@app.delete("/api/categories/{category_id}")
def delete_category(category_id: int, request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        current = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Categoria não encontrada.")
        if current["name"] == "Outros":
            raise HTTPException(status_code=400, detail="A categoria Outros não pode ser removida.")
        outros = conn.execute("SELECT id FROM categories WHERE name = 'Outros'").fetchone()
        if outros:
            conn.execute(
                "UPDATE expenses SET category_id = ? WHERE category_id = ?",
                (outros["id"], category_id),
            )
            conn.execute(
                "UPDATE recurring SET category_id = ? WHERE category_id = ?",
                (outros["id"], category_id),
            )
        conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        return {"ok": True}


@app.get("/api/rules")
def list_rules(request: Request, category_id: int | None = None) -> list[dict]:
    require_auth(request)
    with get_db() as conn:
        if category_id:
            rows = conn.execute(
                """
                SELECT r.*, c.name AS category_name
                FROM category_rules r
                JOIN categories c ON c.id = r.category_id
                WHERE r.category_id = ?
                ORDER BY r.learned DESC, r.weight DESC, r.keyword
                """,
                (category_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.*, c.name AS category_name
                FROM category_rules r
                JOIN categories c ON c.id = r.category_id
                ORDER BY c.name, r.learned DESC, r.keyword
                """
            ).fetchall()
        return rows_to_list(rows)


@app.post("/api/rules")
def create_rule(payload: RuleIn, request: Request) -> dict:
    require_auth(request)
    keyword = payload.keyword.strip().lower()
    with get_db() as conn:
        category = conn.execute("SELECT id FROM categories WHERE id = ?", (payload.category_id,)).fetchone()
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
    require_auth(request)
    with get_db() as conn:
        conn.execute("DELETE FROM category_rules WHERE id = ?", (rule_id,))
        return {"ok": True}


@app.get("/api/recurring")
def list_recurring(request: Request) -> list[dict]:
    require_auth(request)
    with get_db() as conn:
        apply_due_recurring(conn)
        rows = conn.execute(
            """
            SELECT r.*, c.name AS category_name, c.color AS category_color, c.icon AS category_icon
            FROM recurring r
            LEFT JOIN categories c ON c.id = r.category_id
            ORDER BY r.active DESC, r.day_of_month, r.description
            """
        ).fetchall()
        return rows_to_list(rows)


@app.post("/api/recurring")
def create_recurring(payload: RecurringIn, request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        category_id = payload.category_id
        if not category_id:
            category_id = categorize(conn, payload.description)["category_id"]
        elif payload.description:
            learn_from_correction(conn, payload.description, category_id)
        cur = conn.execute(
            """
            INSERT INTO recurring (
                description, amount, category_id, payment_method, day_of_month,
                notes, active, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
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
    require_auth(request)
    with get_db() as conn:
        current = conn.execute("SELECT * FROM recurring WHERE id = ?", (recurring_id,)).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Recorrência não encontrada.")
        conn.execute(
            """
            UPDATE recurring
            SET description = ?, amount = ?, category_id = ?, payment_method = ?,
                day_of_month = ?, notes = ?, active = ?
            WHERE id = ?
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
            ),
        )
        row = conn.execute("SELECT * FROM recurring WHERE id = ?", (recurring_id,)).fetchone()
        return dict(row)


@app.delete("/api/recurring/{recurring_id}")
def delete_recurring(recurring_id: int, request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        conn.execute("DELETE FROM recurring WHERE id = ?", (recurring_id,))
        return {"ok": True}


@app.post("/api/recurring/apply")
def apply_recurring(request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        created = apply_due_recurring(conn)
        return {"created": created}


@app.put("/api/settings")
def update_settings(payload: SettingsIn, request: Request) -> dict:
    require_auth(request)
    with get_db() as conn:
        if payload.display_name is not None:
            set_setting(conn, "display_name", payload.display_name.strip() or "Minhas finanças")
        if payload.monthly_budget is not None:
            set_setting(conn, "monthly_budget", str(max(payload.monthly_budget, 0)))
        if payload.new_password:
            stored = get_setting(conn, "password_hash")
            if not payload.current_password or not stored or not verify_password(payload.current_password, stored):
                raise HTTPException(status_code=400, detail="Senha atual incorreta.")
            if len(payload.new_password.strip()) < 4:
                raise HTTPException(status_code=400, detail="A nova senha precisa ter pelo menos 4 caracteres.")
            set_setting(conn, "password_hash", hash_password(payload.new_password.strip()))
        return {
            "display_name": get_setting(conn, "display_name", "Minhas finanças"),
            "monthly_budget": float(get_setting(conn, "monthly_budget", "0") or 0),
        }


@app.get("/api/export.csv")
def export_csv(request: Request, month: str | None = None):
    require_auth(request)
    clauses = ["1=1"]
    params: list[Any] = []
    if month:
        start, end = month_bounds(month)
        clauses.append("e.date BETWEEN ? AND ?")
        params.extend([start, end])
    with get_db() as conn:
        rows = conn.execute(
            expense_query() + f" WHERE {' AND '.join(clauses)} ORDER BY e.date, e.id",
            params,
        ).fetchall()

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
    filename = f"despesas-{month or 'todas'}.csv"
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
