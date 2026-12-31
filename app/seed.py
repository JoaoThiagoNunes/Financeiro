from __future__ import annotations

CATEGORIES = [
    {"name": "Alimentação", "color": "#d97706", "icon": "🍽️"},
    {"name": "Transporte", "color": "#2563eb", "icon": "🚗"},
    {"name": "Moradia", "color": "#7c3aed", "icon": "🏠"},
    {"name": "Saúde", "color": "#dc2626", "icon": "💊"},
    {"name": "Lazer", "color": "#ca8a04", "icon": "🎬"},
    {"name": "Educação", "color": "#059669", "icon": "📚"},
    {"name": "Compras", "color": "#db2777", "icon": "🛍️"},
    {"name": "Assinaturas", "color": "#4f46e5", "icon": "📺"},
    {"name": "Pets", "color": "#92400e", "icon": "🐾"},
    {"name": "Vestuário", "color": "#7c3aed", "icon": "👕"},
    {"name": "Impostos e taxas", "color": "#475569", "icon": "🧾"},
    {"name": "Cuidados pessoais", "color": "#0d9488", "icon": "💇"},
    {"name": "Outros", "color": "#64748b", "icon": "📦"},
]

# keyword -> (category_name, weight)
RULES: list[tuple[str, str, int]] = [
    # Alimentação
    ("ifood", "Alimentação", 5),
    ("rappi", "Alimentação", 5),
    ("uber eats", "Alimentação", 5),
    ("aiqfome", "Alimentação", 5),
    ("mercado", "Alimentação", 3),
    ("supermercado", "Alimentação", 4),
    ("hipermercado", "Alimentação", 4),
    ("atacadao", "Alimentação", 4),
    ("atacadão", "Alimentação", 4),
    ("assai", "Alimentação", 4),
    ("assaí", "Alimentação", 4),
    ("carrefour", "Alimentação", 4),
    ("pao de acucar", "Alimentação", 4),
    ("pão de açúcar", "Alimentação", 4),
    ("extra hiper", "Alimentação", 3),
    ("padaria", "Alimentação", 4),
    ("acougue", "Alimentação", 4),
    ("açougue", "Alimentação", 4),
    ("hortifruti", "Alimentação", 4),
    ("sacolao", "Alimentação", 4),
    ("sacolão", "Alimentação", 4),
    ("restaurante", "Alimentação", 4),
    ("lanchonete", "Alimentação", 4),
    ("pizzaria", "Alimentação", 4),
    ("hamburguer", "Alimentação", 3),
    ("mcdonald", "Alimentação", 5),
    ("burger king", "Alimentação", 5),
    ("bk ", "Alimentação", 2),
    ("subway", "Alimentação", 4),
    ("starbucks", "Alimentação", 4),
    ("cafe", "Alimentação", 2),
    ("café", "Alimentação", 2),
    ("almoco", "Alimentação", 3),
    ("almoço", "Alimentação", 3),
    ("jantar", "Alimentação", 3),
    ("lanche", "Alimentação", 3),
    ("pizza", "Alimentação", 3),
    ("acai", "Alimentação", 3),
    ("açaí", "Alimentação", 3),
    ("sorvete", "Alimentação", 3),
    ("feira", "Alimentação", 3),
    ("açougue", "Alimentação", 4),
    ("delivery", "Alimentação", 2),
    ("ze delivery", "Alimentação", 4),
    ("zé delivery", "Alimentação", 4),
    # Transporte
    ("uber", "Transporte", 4),
    ("99app", "Transporte", 5),
    ("99 pop", "Transporte", 5),
    ("taxi", "Transporte", 4),
    ("táxi", "Transporte", 4),
    ("combustivel", "Transporte", 4),
    ("combustível", "Transporte", 4),
    ("gasolina", "Transporte", 5),
    ("etanol", "Transporte", 4),
    ("alcool", "Transporte", 3),
    ("álcool", "Transporte", 3),
    ("diesel", "Transporte", 4),
    ("posto", "Transporte", 3),
    ("ipiranga", "Transporte", 4),
    ("shell", "Transporte", 3),
    ("petrobras", "Transporte", 4),
    ("estacionamento", "Transporte", 4),
    ("zona azul", "Transporte", 4),
    ("pedagio", "Transporte", 5),
    ("pedágio", "Transporte", 5),
    ("sem parar", "Transporte", 5),
    ("conectcar", "Transporte", 5),
    ("veloe", "Transporte", 5),
    ("metro", "Transporte", 3),
    ("metrô", "Transporte", 3),
    ("onibus", "Transporte", 3),
    ("ônibus", "Transporte", 3),
    ("bilhete unico", "Transporte", 5),
    ("bilhete único", "Transporte", 5),
    ("passagem", "Transporte", 2),
    ("oficina", "Transporte", 3),
    ("mecanico", "Transporte", 3),
    ("mecânico", "Transporte", 3),
    ("pneu", "Transporte", 3),
    ("ipva", "Impostos e taxas", 5),
    ("seguro auto", "Transporte", 4),
    ("estacionar", "Transporte", 3),
    # Moradia
    ("aluguel", "Moradia", 5),
    ("condominio", "Moradia", 5),
    ("condomínio", "Moradia", 5),
    ("iptu", "Impostos e taxas", 5),
    ("energia", "Moradia", 4),
    ("enel", "Moradia", 5),
    ("light", "Moradia", 3),
    ("cemig", "Moradia", 5),
    ("copel", "Moradia", 5),
    ("celesc", "Moradia", 5),
    ("conta de luz", "Moradia", 5),
    ("luz", "Moradia", 2),
    ("agua", "Moradia", 3),
    ("água", "Moradia", 3),
    ("sabesp", "Moradia", 5),
    ("copasa", "Moradia", 5),
    ("sanepar", "Moradia", 5),
    ("gas encanado", "Moradia", 5),
    ("gás", "Moradia", 3),
    ("comgas", "Moradia", 5),
    ("comgás", "Moradia", 5),
    ("internet", "Moradia", 4),
    ("vivo fibra", "Moradia", 5),
    ("claro net", "Moradia", 5),
    ("oi fibra", "Moradia", 5),
    ("tim live", "Moradia", 5),
    ("vivo", "Moradia", 2),
    ("claro", "Moradia", 2),
    ("tim", "Moradia", 2),
    ("reforma", "Moradia", 3),
    ("material de construcao", "Moradia", 4),
    ("material de construção", "Moradia", 4),
    ("diarista", "Moradia", 4),
    ("faxina", "Moradia", 3),
    # Saúde
    ("farmacia", "Saúde", 5),
    ("farmácia", "Saúde", 5),
    ("drogaria", "Saúde", 5),
    ("drogasil", "Saúde", 5),
    ("droga raia", "Saúde", 5),
    ("pacheco", "Saúde", 4),
    ("pague menos", "Saúde", 5),
    ("hospital", "Saúde", 4),
    ("clinica", "Saúde", 4),
    ("clínica", "Saúde", 4),
    ("medico", "Saúde", 4),
    ("médico", "Saúde", 4),
    ("dentista", "Saúde", 5),
    ("laboratorio", "Saúde", 4),
    ("laboratório", "Saúde", 4),
    ("exame", "Saúde", 3),
    ("unimed", "Saúde", 5),
    ("amil", "Saúde", 5),
    ("sulamerica", "Saúde", 5),
    ("sulamérica", "Saúde", 5),
    ("bradesco saude", "Saúde", 5),
    ("plano de saude", "Saúde", 5),
    ("plano de saúde", "Saúde", 5),
    ("psicologo", "Saúde", 4),
    ("psicólogo", "Saúde", 4),
    ("fisioterapia", "Saúde", 4),
    ("academia", "Saúde", 3),
    ("smart fit", "Saúde", 5),
    ("remedio", "Saúde", 4),
    ("remédio", "Saúde", 4),
    # Lazer
    ("cinema", "Lazer", 4),
    ("ingresso", "Lazer", 3),
    ("show", "Lazer", 2),
    ("teatro", "Lazer", 4),
    ("steam", "Lazer", 4),
    ("playstation", "Lazer", 4),
    ("xbox", "Lazer", 4),
    ("nintendo", "Lazer", 4),
    ("ingresso.com", "Lazer", 5),
    ("sympla", "Lazer", 4),
    ("bar ", "Lazer", 2),
    ("cerveja", "Lazer", 3),
    ("balada", "Lazer", 4),
    ("viagem", "Lazer", 3),
    ("hotel", "Lazer", 3),
    ("airbnb", "Lazer", 4),
    ("booking", "Lazer", 3),
    ("parque", "Lazer", 2),
    # Educação
    ("curso", "Educação", 3),
    ("udemy", "Educação", 5),
    ("alura", "Educação", 5),
    ("coursera", "Educação", 5),
    ("rocketseat", "Educação", 5),
    ("livro", "Educação", 3),
    ("livraria", "Educação", 4),
    ("escola", "Educação", 4),
    ("faculdade", "Educação", 5),
    ("universidade", "Educação", 4),
    ("mensalidade escolar", "Educação", 5),
    ("material escolar", "Educação", 4),
    ("idioma", "Educação", 3),
    ("ingles", "Educação", 3),
    ("inglês", "Educação", 3),
    # Compras
    ("amazon", "Compras", 4),
    ("mercado livre", "Compras", 5),
    ("mercadolivre", "Compras", 5),
    ("shopee", "Compras", 5),
    ("magalu", "Compras", 5),
    ("magazine luiza", "Compras", 5),
    ("americanas", "Compras", 4),
    ("aliexpress", "Compras", 5),
    ("shein", "Compras", 5),
    ("casas bahia", "Compras", 5),
    ("ponto frio", "Compras", 4),
    ("kabum", "Compras", 4),
    ("kabúm", "Compras", 4),
    ("pichau", "Compras", 4),
    ("terabyte", "Compras", 3),
    # Assinaturas
    ("netflix", "Assinaturas", 5),
    ("spotify", "Assinaturas", 5),
    ("disney", "Assinaturas", 4),
    ("disney+", "Assinaturas", 5),
    ("prime video", "Assinaturas", 5),
    ("amazon prime", "Assinaturas", 5),
    ("hbo", "Assinaturas", 5),
    ("max ", "Assinaturas", 2),
    ("youtube premium", "Assinaturas", 5),
    ("youtube", "Assinaturas", 3),
    ("icloud", "Assinaturas", 5),
    ("google one", "Assinaturas", 5),
    ("chatgpt", "Assinaturas", 5),
    ("openai", "Assinaturas", 4),
    ("microsoft 365", "Assinaturas", 5),
    ("office 365", "Assinaturas", 5),
    ("adobe", "Assinaturas", 4),
    ("canva", "Assinaturas", 4),
    ("deezer", "Assinaturas", 5),
    ("apple music", "Assinaturas", 5),
    ("paramount", "Assinaturas", 5),
    ("globoplay", "Assinaturas", 5),
    ("crunchyroll", "Assinaturas", 5),
    ("telecine", "Assinaturas", 5),
    # Pets
    ("petshop", "Pets", 5),
    ("pet shop", "Pets", 5),
    ("racao", "Pets", 5),
    ("ração", "Pets", 5),
    ("veterinario", "Pets", 5),
    ("veterinário", "Pets", 5),
    ("cobasi", "Pets", 5),
    ("petz", "Pets", 5),
    ("banho e tosa", "Pets", 5),
    # Vestuário
    ("renner", "Vestuário", 5),
    ("riachuelo", "Vestuário", 5),
    ("c&a", "Vestuário", 5),
    ("cea ", "Vestuário", 3),
    ("zara", "Vestuário", 5),
    ("nike", "Vestuário", 4),
    ("adidas", "Vestuário", 4),
    ("centauro", "Vestuário", 4),
    ("netshoes", "Vestuário", 5),
    ("roupa", "Vestuário", 3),
    ("calcado", "Vestuário", 3),
    ("calçado", "Vestuário", 3),
    ("tenis", "Vestuário", 3),
    ("tênis", "Vestuário", 3),
    ("sapato", "Vestuário", 3),
    # Impostos
    ("darf", "Impostos e taxas", 5),
    ("imposto", "Impostos e taxas", 4),
    ("irpf", "Impostos e taxas", 5),
    ("inss", "Impostos e taxas", 4),
    ("das ", "Impostos e taxas", 3),
    ("simples nacional", "Impostos e taxas", 5),
    ("taxa", "Impostos e taxas", 2),
    ("multa", "Impostos e taxas", 3),
    ("cartorio", "Impostos e taxas", 4),
    ("cartório", "Impostos e taxas", 4),
    # Cuidados pessoais
    ("salao", "Cuidados pessoais", 4),
    ("salão", "Cuidados pessoais", 4),
    ("barbeiro", "Cuidados pessoais", 5),
    ("cabeleireiro", "Cuidados pessoais", 5),
    ("manicure", "Cuidados pessoais", 5),
    ("estetica", "Cuidados pessoais", 4),
    ("estética", "Cuidados pessoais", 4),
    ("perfume", "Cuidados pessoais", 3),
    ("cosmetico", "Cuidados pessoais", 3),
    ("cosmético", "Cuidados pessoais", 3),
    ("boticario", "Cuidados pessoais", 5),
    ("boticário", "Cuidados pessoais", 5),
    ("natura", "Cuidados pessoais", 4),
    ("sephora", "Cuidados pessoais", 5),
]


DEFAULT_PROFILES = [
    {"name": "Pessoal", "kind": "personal", "is_default": 1},
    {"name": "Empresa", "kind": "company", "is_default": 1},
]


def seed_profile(conn, profile_id: int) -> None:
    count = conn.execute(
        "SELECT COUNT(*) AS n FROM categories WHERE profile_id = ?",
        (profile_id,),
    ).fetchone()["n"]
    if count:
        return

    name_to_id: dict[str, int] = {}
    for cat in CATEGORIES:
        cur = conn.execute(
            """
            INSERT INTO categories (profile_id, name, color, icon, monthly_budget, is_system)
            VALUES (?, ?, ?, ?, 0, 1)
            """,
            (profile_id, cat["name"], cat["color"], cat["icon"]),
        )
        name_to_id[cat["name"]] = cur.lastrowid

    for keyword, category_name, weight in RULES:
        category_id = name_to_id.get(category_name)
        if not category_id:
            continue
        conn.execute(
            """
            INSERT OR IGNORE INTO category_rules (category_id, keyword, weight, learned)
            VALUES (?, ?, ?, 0)
            """,
            (category_id, keyword.strip().lower(), weight),
        )


def ensure_default_profiles(conn) -> None:
    from datetime import datetime, timezone

    stamp = datetime.now(timezone.utc).isoformat()
    existing = {
        row["name"]: row["id"]
        for row in conn.execute("SELECT id, name FROM profiles").fetchall()
    }

    # Bancos antigos tinham um único conjunto de dados: eles ficam no perfil Pessoal.
    legacy_categories = conn.execute("SELECT COUNT(*) AS n FROM categories").fetchone()["n"]
    if not existing and legacy_categories:
        conn.execute(
            """
            INSERT INTO profiles (name, kind, monthly_budget, is_default, created_at)
            VALUES ('Pessoal', 'personal', 0, 1, ?)
            """,
            (stamp,),
        )
        pessoal_id = conn.execute("SELECT id FROM profiles WHERE name = 'Pessoal'").fetchone()["id"]
        conn.execute("UPDATE categories SET profile_id = ? WHERE profile_id IS NULL OR profile_id = 1", (pessoal_id,))
        conn.execute("UPDATE expenses SET profile_id = ? WHERE profile_id IS NULL", (pessoal_id,))
        conn.execute("UPDATE recurring SET profile_id = ? WHERE profile_id IS NULL", (pessoal_id,))
        existing["Pessoal"] = pessoal_id

    for item in DEFAULT_PROFILES:
        if item["name"] in existing:
            continue
        conn.execute(
            """
            INSERT INTO profiles (name, kind, monthly_budget, is_default, created_at)
            VALUES (?, ?, 0, ?, ?)
            """,
            (item["name"], item["kind"], item["is_default"], stamp),
        )

    budget_row = conn.execute("SELECT value FROM settings WHERE key = 'monthly_budget'").fetchone()
    if budget_row:
        pessoal = conn.execute("SELECT id, monthly_budget FROM profiles WHERE name = 'Pessoal'").fetchone()
        if pessoal and float(pessoal["monthly_budget"] or 0) == 0:
            try:
                conn.execute(
                    "UPDATE profiles SET monthly_budget = ? WHERE id = ?",
                    (float(budget_row["value"] or 0), pessoal["id"]),
                )
            except ValueError:
                pass

    for row in conn.execute("SELECT id FROM profiles").fetchall():
        seed_profile(conn, row["id"])

    pessoal = conn.execute("SELECT id FROM profiles WHERE name = 'Pessoal'").fetchone()
    if pessoal:
        conn.execute(
            "UPDATE categories SET profile_id = ? WHERE profile_id IS NULL",
            (pessoal["id"],),
        )
        conn.execute(
            "UPDATE expenses SET profile_id = ? WHERE profile_id IS NULL",
            (pessoal["id"],),
        )
        conn.execute(
            "UPDATE recurring SET profile_id = ? WHERE profile_id IS NULL",
            (pessoal["id"],),
        )
