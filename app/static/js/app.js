const state = {
  meta: null,
  month: null,
  page: "dashboard",
  editing: null,
  historyFilters: {
    q: "",
    category_id: "",
    payment_method: "",
    start: "",
    end: "",
    min_amount: "",
    max_amount: "",
    sort: "date_desc",
    all_period: false,
  },
  listQuery: {
    categorias: "",
    orcamentos: "",
    recorrentes: "",
  },
};

const titles = {
  dashboard: ["Dashboard", "Visão geral dos seus gastos"],
  lancar: ["Lançar despesa", "Registre um gasto e deixe a categoria ser sugerida"],
  historico: ["Histórico", "Consulte, filtre, edite e exporte seus lançamentos"],
  categorias: ["Categorias", "Ajuste nomes, cores e as regras de classificação automática"],
  orcamentos: ["Orçamentos", "Defina tetos mensais e acompanhe o consumo"],
  recorrentes: ["Recorrentes", "Contas fixas lançadas automaticamente todo mês"],
  config: ["Configurações", "Nome, senha, backup e orçamento do perfil ativo"],
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function money(value) {
  return (Number(value) || 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}

function fold(value) {
  return String(value || "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

function brDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

function monthLabel(month) {
  const [y, m] = month.split("-");
  const date = new Date(Number(y), Number(m) - 1, 1);
  return date.toLocaleDateString("pt-BR", { month: "long", year: "numeric" });
}

function parseAmount(raw) {
  if (typeof raw === "number") return raw;
  const text = String(raw || "").trim();
  if (!text) return 0;
  if (text.includes(",")) return Number(text.replace(/\./g, "").replace(",", "."));
  return Number(text);
}

function toast(message) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = message;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), 2800);
}

async function api(path, options = {}) {
  const opts = {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  };
  if (opts.body && typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  const res = await fetch(path, opts);
  if (res.status === 401) {
    await boot();
    throw new Error("Sessão expirada");
  }
  const type = res.headers.get("content-type") || "";
  const data = type.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail = data && data.detail ? data.detail : "Não foi possível concluir a ação.";
    throw new Error(typeof detail === "string" ? detail : "Erro na requisição");
  }
  return data;
}

function showGate(html) {
  $("#app").classList.add("hidden");
  $("#gate").classList.remove("hidden");
  $("#gate").innerHTML = html;
}

function showApp() {
  $("#gate").classList.add("hidden");
  $("#app").classList.remove("hidden");
}

function currentPage() {
  const hash = location.hash.replace("#/", "") || "dashboard";
  return titles[hash] ? hash : "dashboard";
}

function setNav(page) {
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
  const [title, subtitle] = titles[page];
  $("#page-title").textContent = title;
  $("#page-subtitle").textContent = subtitle;
}

async function boot() {
  const status = await fetch("/api/auth/status", { credentials: "same-origin" }).then((r) => r.json());
  if (status.setup_required) {
    renderSetup();
    return;
  }
  if (!status.authenticated) {
    renderLogin(status.display_name);
    return;
  }
  showApp();
  state.meta = await api("/api/meta");
  state.month = state.month || state.meta.current_month;
  renderProfileTabs();
  $("#brand-name").textContent = `${state.meta.display_name} · ${state.meta.profile.name}`;
  $("#month-input").value = state.month;
  await render();
}

function renderProfileTabs() {
  const profiles = state.meta?.profiles || [];
  const activeId = state.meta?.profile?.id;
  const html = `
    ${profiles.map((p) => `<button type="button" data-profile="${p.id}" class="${p.id === activeId ? "active" : ""}">${escapeHtml(p.name)}</button>`).join("")}
    <button type="button" data-new-profile="1">+ Perfil</button>
  `;
  const tabs = $("#profile-tabs");
  if (tabs) {
    tabs.innerHTML = html;
    bindProfileTabs(tabs);
  }
}

function bindProfileTabs(root) {
  $$("[data-profile]", root).forEach((btn) => {
    btn.onclick = async () => {
      const id = Number(btn.dataset.profile);
      if (id === state.meta.profile.id) return;
      await api(`/api/profiles/${id}/activate`, { method: "POST" });
      state.meta = await api("/api/meta");
      renderProfileTabs();
      $("#brand-name").textContent = `${state.meta.display_name} · ${state.meta.profile.name}`;
      await render();
    };
  });
  const add = $("[data-new-profile]", root);
  if (add) add.onclick = openCreateProfile;
}

function openCreateProfile() {
  openModal(`
    <h3>Novo perfil</h3>
    <p class="muted">Os lançamentos, categorias e orçamentos ficam separados por perfil.</p>
    <form class="form" id="profile-form">
      <div class="field"><label>Nome</label><input name="name" required placeholder="Ex.: Empresa 2, Casa" /></div>
      <div class="modal-actions">
        <button class="btn ghost" type="button" id="close-modal">Cancelar</button>
        <button class="btn primary" type="submit">Criar</button>
      </div>
    </form>
  `);
  $("#close-modal").onclick = closeModal;
  $("#profile-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const name = new FormData(ev.target).get("name");
    try {
      await api("/api/profiles", { method: "POST", body: { name } });
      closeModal();
      state.meta = await api("/api/meta");
      renderProfileTabs();
      $("#brand-name").textContent = `${state.meta.display_name} · ${state.meta.profile.name}`;
      toast("Perfil criado.");
      await render();
    } catch (err) {
      toast(err.message);
    }
  };
}

function renderSetup() {
  showGate(`
    <form class="gate-card" id="setup-form">
      <h1>Bem-vindo</h1>
      <p>Configure o acesso local. Os dados ficam neste servidor, no arquivo SQLite.</p>
      <div class="field"><label>Nome do painel</label><input name="display_name" value="Minhas finanças" /></div>
      <div class="field" style="margin-top:12px"><label>Senha de acesso</label><input name="password" type="password" minlength="4" required /></div>
      <div class="field" style="margin-top:12px"><label>Orçamento mensal geral (opcional)</label><input name="monthly_budget" placeholder="0,00" /></div>
      <button class="btn primary" style="margin-top:18px;width:100%" type="submit">Começar</button>
    </form>
  `);
  $("#setup-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    try {
      await api("/api/auth/setup", {
        method: "POST",
        body: {
          display_name: fd.get("display_name"),
          password: fd.get("password"),
          monthly_budget: parseAmount(fd.get("monthly_budget")),
        },
      });
      await boot();
    } catch (err) {
      toast(err.message);
    }
  };
}

function renderLogin(name) {
  showGate(`
    <form class="gate-card" id="login-form">
      <h1>${name || "Financeiro"}</h1>
      <p>Entre com a senha definida neste servidor.</p>
      <div class="field"><label>Senha</label><input name="password" type="password" required /></div>
      <button class="btn primary" style="margin-top:18px;width:100%" type="submit">Entrar</button>
    </form>
  `);
  $("#login-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    try {
      await api("/api/auth/login", { method: "POST", body: { password: fd.get("password") } });
      await boot();
    } catch (err) {
      toast(err.message);
    }
  };
}

async function render() {
  state.page = currentPage();
  setNav(state.page);
  $("#sidebar").classList.remove("open");
  const view = $("#view");
  view.innerHTML = `<div class="empty">Carregando...</div>`;
  try {
    if (state.page === "dashboard") await renderDashboard(view);
    if (state.page === "lancar") renderLaunch(view);
    if (state.page === "historico") await renderHistory(view);
    if (state.page === "categorias") await renderCategories(view);
    if (state.page === "orcamentos") await renderBudgets(view);
    if (state.page === "recorrentes") await renderRecurring(view);
    if (state.page === "config") renderConfig(view);
  } catch (err) {
    view.innerHTML = `<div class="card empty">${err.message}</div>`;
  }
}

function categoryOptions(selected) {
  return (state.meta.categories || [])
    .map((c) => `<option value="${c.id}" ${Number(selected) === c.id ? "selected" : ""}>${escapeHtml(c.icon)} ${escapeHtml(c.name)}</option>`)
    .join("");
}

function paymentOptions(selected) {
  return (state.meta.payment_methods || [])
    .map((m) => `<option ${m === selected ? "selected" : ""}>${m}</option>`)
    .join("");
}

function expenseForm(expense = {}) {
  const today = state.meta.today;
  return `
    <form class="form" id="expense-form">
      <div class="field">
        <label>Descrição</label>
        <input name="description" required placeholder="Ex.: iFood, Uber, farmácia, aluguel" value="${escapeHtml(expense.description || "")}" />
      </div>
      <div class="hint-box" id="suggest-box">A categoria será sugerida automaticamente enquanto você digita.</div>
      <div class="form-row">
        <div class="field"><label>Valor</label><input name="amount" required placeholder="0,00" value="${expense.amount ? String(expense.amount).replace(".", ",") : ""}" /></div>
        <div class="field"><label>Data</label><input type="date" name="date" required value="${expense.date || today}" /></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Categoria</label><select name="category_id">${categoryOptions(expense.category_id)}</select></div>
        <div class="field"><label>Pagamento</label><select name="payment_method">${paymentOptions(expense.payment_method || "PIX")}</select></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Parcelas no crédito</label><input type="number" min="1" max="48" name="installments" value="${expense.installment_total || 1}" ${expense.id ? "disabled" : ""} /></div>
        <div class="field"><label>Observações</label><input name="notes" value="${escapeHtml(expense.notes || "")}" /></div>
      </div>
      <div style="display:flex;gap:8px">
        <button class="btn primary" type="submit">${expense.id ? "Salvar alterações" : "Lançar despesa"}</button>
        ${expense.id ? `<button class="btn ghost" type="button" id="cancel-edit">Cancelar</button>` : ""}
      </div>
    </form>
  `;
}

function bindExpenseForm(root, expense = null) {
  const form = $("#expense-form", root);
  const desc = form.description;
  const cat = form.category_id;
  const box = $("#suggest-box", root);
  let suggestedId = expense?.category_id || null;
  let timer = null;

  const suggest = async () => {
    const description = desc.value.trim();
    if (!description) {
      box.textContent = "A categoria será sugerida automaticamente enquanto você digita.";
      return;
    }
    const result = await api(`/api/categorize?description=${encodeURIComponent(description)}`);
    suggestedId = result.category_id;
    if (!expense || !cat.dataset.touched) cat.value = result.category_id;
    const conf = Math.round((result.confidence || 0) * 100);
    box.textContent = result.matched_keyword
      ? `Sugestão: ${result.category_name} (${conf}% · regra "${result.matched_keyword}"). Você pode trocar se quiser.`
      : `Sugestão: ${result.category_name}. Sem regra clara ainda — o sistema aprende quando você corrige.`;
  };

  desc.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => suggest().catch(() => {}), 220);
  });
  cat.addEventListener("change", () => {
    cat.dataset.touched = "1";
  });
  if (desc.value) suggest().catch(() => {});

  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const payload = {
      description: form.description.value.trim(),
      amount: parseAmount(form.amount.value),
      date: form.date.value,
      category_id: Number(form.category_id.value),
      payment_method: form.payment_method.value,
      notes: form.notes.value.trim(),
      installments: Number(form.installments?.value || 1),
      learn: true,
    };
    if (!payload.amount || payload.amount <= 0) {
      toast("Informe um valor válido.");
      return;
    }
    try {
      if (expense?.id) {
        await api(`/api/expenses/${expense.id}`, { method: "PUT", body: payload });
        toast("Despesa atualizada.");
        closeModal();
        await render();
      } else {
        const created = await api("/api/expenses", { method: "POST", body: payload });
        const n = created.items.length;
        toast(n > 1 ? `${n} parcelas lançadas.` : "Despesa lançada.");
        form.reset();
        form.date.value = state.meta.today;
        form.installments.value = 1;
        cat.dataset.touched = "";
        box.textContent = "A categoria será sugerida automaticamente enquanto você digita.";
        state.meta = await api("/api/meta");
      }
    } catch (err) {
      toast(err.message);
    }
  };
}

async function renderDashboard(view) {
  const data = await api(`/api/dashboard?month=${state.month}`);
  const variation = data.variation == null ? "Sem base no mês anterior" :
    `${data.variation > 0 ? "+" : ""}${data.variation}% vs mês anterior`;
  const variationClass = data.variation > 0 ? "up" : "down";
  view.innerHTML = `
    ${data.alerts.map((a) => `<div class="alert">${a.message}</div>`).join("")}
    <section class="grid metrics">
      <article class="card metric"><div class="label">Gasto do mês</div><div class="value">${money(data.total)}</div><div class="hint ${variationClass}">${variation}</div></article>
      <article class="card metric"><div class="label">Lançamentos</div><div class="value">${data.count}</div><div class="hint">Média diária ${money(data.daily_average)}</div></article>
      <article class="card metric"><div class="label">Maior categoria</div><div class="value" style="font-size:22px">${data.biggest_category ? data.biggest_category.icon + " " + data.biggest_category.name : "—"}</div><div class="hint">${data.biggest_category ? money(data.biggest_category.total) : "Sem gastos"}</div></article>
      <article class="card metric"><div class="label">Orçamento restante</div><div class="value" style="font-size:22px">${data.budget_remaining == null ? "Não definido" : money(data.budget_remaining)}</div><div class="hint">${data.monthly_budget ? "Teto " + money(data.monthly_budget) : "Defina em Orçamentos"}</div></article>
    </section>
    <section class="grid two" style="margin-top:16px">
      <article class="card">
        <h2>Gastos por categoria</h2>
        <canvas id="donut" class="chart-box"></canvas>
        <div class="legend" id="donut-legend"></div>
      </article>
      <article class="card">
        <h2>Evolução em 6 meses</h2>
        <canvas id="bars" class="chart-box"></canvas>
      </article>
    </section>
    <section class="grid cards-2" style="margin-top:16px">
      <article class="card">
        <h2>Últimos lançamentos</h2>
        ${expenseTable(data.recent, false)}
      </article>
      <article class="card">
        <h2>Maiores gastos</h2>
        ${expenseTable(data.top, false)}
      </article>
    </section>
  `;
  drawDonut($("#donut"), data.by_category);
  drawBars($("#bars"), data.evolution);
  $("#donut-legend").innerHTML = data.by_category.length
    ? data.by_category.map((c) => `<div class="legend-row"><span><i class="swatch" style="background:${c.color}"></i>${c.icon} ${c.name}</span><strong>${money(c.total)}</strong></div>`).join("")
    : `<div class="muted">Nenhum gasto neste mês.</div>`;
}

function expenseTable(items, actions) {
  if (!items.length) return `<div class="empty">Nenhuma despesa encontrada.</div>`;
  return `
    <div class="table-wrap${actions ? " wide" : ""}">
      <table>
        <thead><tr><th class="nowrap">Data</th><th>Descrição</th><th>Categoria</th><th class="nowrap">Valor</th>${actions ? "<th></th>" : ""}</tr></thead>
        <tbody>
          ${items.map((e) => `
            <tr>
              <td class="nowrap">${brDate(e.date)}</td>
              <td class="desc">${escapeHtml(e.description)}<div class="muted">${escapeHtml(e.payment_method)}${e.auto_categorized ? " · auto" : ""}</div></td>
              <td><span class="pill">${escapeHtml(e.category_icon || "📦")} ${escapeHtml(e.category_name || "Sem categoria")}</span></td>
              <td class="nowrap">${money(e.amount)}</td>
              ${actions ? `<td class="row-actions">
                <button class="btn ghost" data-edit="${e.id}">Editar</button>
                <button class="btn danger" data-del="${e.id}" data-group="${e.installment_group || ""}">Excluir</button>
              </td>` : ""}
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
  `;
}

function renderLaunch(view) {
  view.innerHTML = `<article class="card"><p class="muted">Lançando em <strong>${escapeHtml(state.meta.profile.name)}</strong></p>${expenseForm()}</article>`;
  bindExpenseForm(view);
}

function historyParams() {
  const f = state.historyFilters;
  const params = new URLSearchParams();
  if (f.all_period) {
    if (f.start) params.set("start", f.start);
    if (f.end) params.set("end", f.end);
  } else if (f.start || f.end) {
    if (f.start) params.set("start", f.start);
    if (f.end) params.set("end", f.end);
  } else {
    params.set("month", state.month);
  }
  if (f.q.trim()) params.set("q", f.q.trim());
  if (f.category_id) params.set("category_id", f.category_id);
  if (f.payment_method) params.set("payment_method", f.payment_method);
  const minAmount = parseAmount(f.min_amount);
  const maxAmount = parseAmount(f.max_amount);
  if (f.min_amount !== "" && Number.isFinite(minAmount)) params.set("min_amount", String(minAmount));
  if (f.max_amount !== "" && Number.isFinite(maxAmount)) params.set("max_amount", String(maxAmount));
  params.set("sort", f.sort || "date_desc");
  return params;
}

function readHistoryFilters() {
  state.historyFilters = {
    q: $("#q")?.value || "",
    category_id: $("#filter-cat")?.value || "",
    payment_method: $("#filter-pay")?.value || "",
    start: $("#filter-start")?.value || "",
    end: $("#filter-end")?.value || "",
    min_amount: $("#filter-min")?.value || "",
    max_amount: $("#filter-max")?.value || "",
    sort: $("#filter-sort")?.value || "date_desc",
    all_period: Boolean($("#filter-all")?.checked),
  };
}

async function renderHistory(view) {
  const f = state.historyFilters;
  view.innerHTML = `
    <article class="card">
      <div class="filters">
        <div class="field search-span">
          <label>Pesquisar</label>
          <input id="q" placeholder="Descrição, observação ou categoria" value="${escapeHtml(f.q)}" />
        </div>
        <div class="field"><label>Categoria</label><select id="filter-cat"><option value="">Todas</option>${categoryOptions(f.category_id)}</select></div>
        <div class="field"><label>Pagamento</label><select id="filter-pay"><option value="">Todos</option>${paymentOptions(f.payment_method)}</select></div>
        <div class="field"><label>De</label><input type="date" id="filter-start" value="${f.start}" /></div>
        <div class="field"><label>Até</label><input type="date" id="filter-end" value="${f.end}" /></div>
        <div class="field"><label>Valor mínimo</label><input id="filter-min" placeholder="0,00" value="${escapeHtml(f.min_amount)}" /></div>
        <div class="field"><label>Valor máximo</label><input id="filter-max" placeholder="0,00" value="${escapeHtml(f.max_amount)}" /></div>
        <div class="field">
          <label>Ordenar</label>
          <select id="filter-sort">
            <option value="date_desc" ${f.sort === "date_desc" ? "selected" : ""}>Mais recentes</option>
            <option value="date_asc" ${f.sort === "date_asc" ? "selected" : ""}>Mais antigos</option>
            <option value="amount_desc" ${f.sort === "amount_desc" ? "selected" : ""}>Maior valor</option>
            <option value="amount_asc" ${f.sort === "amount_asc" ? "selected" : ""}>Menor valor</option>
            <option value="name_asc" ${f.sort === "name_asc" ? "selected" : ""}>Descrição A-Z</option>
          </select>
        </div>
        <div class="field">
          <label>Período</label>
          <label class="muted" style="display:flex;gap:8px;align-items:center;min-height:42px">
            <input type="checkbox" id="filter-all" ${f.all_period ? "checked" : ""} />
            Todo o histórico
          </label>
        </div>
      </div>
      <div class="filters-actions" style="margin-bottom:14px">
        <button class="btn" id="apply-filters" type="button">Aplicar filtros</button>
        <button class="btn" id="clear-filters" type="button">Limpar filtros</button>
        <button class="btn" id="export-btn" type="button">Exportar CSV</button>
      </div>
      <div class="filters-summary">
        <p class="muted" id="history-total"></p>
      </div>
      <div id="history-table"></div>
    </article>
  `;
  const load = async () => {
    readHistoryFilters();
    const data = await api(`/api/expenses?${historyParams()}`);
    $("#history-table").innerHTML = expenseTable(data.items, true);
    $("#history-total").textContent = `${data.count} lançamentos · ${money(data.total)}`;
    $$("[data-edit]").forEach((btn) => btn.onclick = () => openEdit(Number(btn.dataset.edit), data.items));
    $$("[data-del]").forEach((btn) => btn.onclick = () => removeExpense(Number(btn.dataset.del), btn.dataset.group));
  };
  let timer = null;
  const reload = () => load().catch((e) => toast(e.message));
  $("#q").oninput = () => { clearTimeout(timer); timer = setTimeout(reload, 200); };
  ["filter-cat", "filter-pay", "filter-start", "filter-end", "filter-sort", "filter-all"].forEach((id) => {
    $(`#${id}`).onchange = reload;
  });
  $("#filter-min").oninput = () => { clearTimeout(timer); timer = setTimeout(reload, 250); };
  $("#filter-max").oninput = () => { clearTimeout(timer); timer = setTimeout(reload, 250); };
  $("#apply-filters").onclick = reload;
  $("#clear-filters").onclick = () => {
    state.historyFilters = {
      q: "", category_id: "", payment_method: "", start: "", end: "",
      min_amount: "", max_amount: "", sort: "date_desc", all_period: false,
    };
    renderHistory(view).catch((e) => toast(e.message));
  };
  $("#export-btn").onclick = () => {
    readHistoryFilters();
    window.location.href = `/api/export.csv?${historyParams()}`;
  };
  await load();
}

function openEdit(id, items) {
  const expense = items.find((e) => e.id === id);
  if (!expense) return;
  openModal(`<h3>Editar despesa</h3>${expenseForm(expense)}`);
  bindExpenseForm($("#modal"), expense);
  const cancel = $("#cancel-edit");
  if (cancel) cancel.onclick = closeModal;
}

async function removeExpense(id, group) {
  const extra = group ? " Esta despesa faz parte de um parcelamento." : "";
  if (!confirm(`Excluir esta despesa?${extra}`)) return;
  const wipeGroup = group && confirm("Excluir também as outras parcelas deste grupo?");
  await api(`/api/expenses/${id}?group=${wipeGroup ? "true" : "false"}`, { method: "DELETE" });
  toast("Despesa excluída.");
  await render();
}

async function renderCategories(view) {
  const [categories, rules] = await Promise.all([api("/api/categories"), api("/api/rules")]);
  state.meta.categories = categories;
  view.innerHTML = `
    <article class="card" style="margin-bottom:16px">
      <div class="field search-span">
        <label>Pesquisar categorias</label>
        <input id="list-q" placeholder="Nome ou palavra-chave" value="${escapeHtml(state.listQuery.categorias)}" />
      </div>
    </article>
    <article class="card" style="margin-bottom:16px">
      <h2>Nova categoria</h2>
      <form class="form" id="cat-form">
        <div class="form-row">
          <div class="field"><label>Nome</label><input name="name" required /></div>
          <div class="field"><label>Ícone</label><input name="icon" value="📦" /></div>
        </div>
        <div class="form-row">
          <div class="field"><label>Cor</label><input type="color" name="color" value="#1f6f64" /></div>
          <div class="field"><label>Orçamento mensal</label><input name="monthly_budget" placeholder="0,00" /></div>
        </div>
        <button class="btn primary" type="submit">Criar categoria</button>
      </form>
    </article>
    <div class="cat-grid">
      ${categories.map((c) => {
        const catRules = rules.filter((r) => r.category_id === c.id).slice(0, 12);
        return `
          <article class="card cat-card" data-search="${escapeHtml(`${c.name} ${rules.filter((r) => r.category_id === c.id).map((r) => r.keyword).join(" ")}`)}">
            <strong>${escapeHtml(c.icon)} ${escapeHtml(c.name)}</strong>
            <span class="muted">Orçamento: ${c.monthly_budget ? money(c.monthly_budget) : "livre"}</span>
            <div class="rules">
              ${catRules.map((r) => `<span class="rule">${escapeHtml(r.keyword)} <button data-rule="${r.id}" title="Remover">×</button></span>`).join("") || "<span class='muted'>Sem regras</span>"}
            </div>
            <form class="rule-form inline-form" data-cat="${c.id}">
              <input name="keyword" placeholder="Nova palavra-chave" />
              <button class="btn" type="submit">+</button>
            </form>
            <div class="row-actions">
              <button class="btn ghost" data-edit-cat="${c.id}">Editar</button>
              ${c.name === "Outros" ? "" : `<button class="btn danger" data-del-cat="${c.id}">Excluir</button>`}
            </div>
          </article>
        `;
      }).join("")}
    </div>
  `;
  const applyCatSearch = () => {
    const query = fold($("#list-q").value).trim();
    state.listQuery.categorias = $("#list-q").value;
    $$(".cat-card").forEach((card) => {
      card.classList.toggle("hidden", Boolean(query) && !fold(card.dataset.search).includes(query));
    });
  };
  $("#list-q").oninput = applyCatSearch;
  applyCatSearch();
  $("#cat-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    await api("/api/categories", {
      method: "POST",
      body: {
        name: fd.get("name"),
        icon: fd.get("icon") || "📦",
        color: fd.get("color"),
        monthly_budget: parseAmount(fd.get("monthly_budget")),
      },
    });
    toast("Categoria criada.");
    await render();
  };
  $$(".rule-form").forEach((form) => {
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      const keyword = form.keyword.value.trim();
      if (!keyword) return;
      await api("/api/rules", { method: "POST", body: { category_id: Number(form.dataset.cat), keyword } });
      toast("Regra adicionada.");
      await render();
    };
  });
  $$("[data-rule]").forEach((btn) => {
    btn.onclick = async () => {
      await api(`/api/rules/${btn.dataset.rule}`, { method: "DELETE" });
      await render();
    };
  });
  $$("[data-del-cat]").forEach((btn) => {
    btn.onclick = async () => {
      if (!confirm("Excluir esta categoria? Os lançamentos vão para Outros.")) return;
      await api(`/api/categories/${btn.dataset.delCat}`, { method: "DELETE" });
      toast("Categoria excluída.");
      await render();
    };
  });
  $$("[data-edit-cat]").forEach((btn) => {
    btn.onclick = () => {
      const cat = categories.find((c) => c.id === Number(btn.dataset.editCat));
      openModal(`
        <h3>Editar categoria</h3>
        <form class="form" id="edit-cat-form">
          <div class="field"><label>Nome</label><input name="name" value="${escapeHtml(cat.name)}" /></div>
          <div class="form-row">
            <div class="field"><label>Ícone</label><input name="icon" value="${escapeHtml(cat.icon)}" /></div>
            <div class="field"><label>Cor</label><input type="color" name="color" value="${cat.color}" /></div>
          </div>
          <div class="field"><label>Orçamento mensal</label><input name="monthly_budget" value="${cat.monthly_budget || ""}" /></div>
          <div class="modal-actions">
            <button class="btn ghost" type="button" id="close-modal">Cancelar</button>
            <button class="btn primary" type="submit">Salvar</button>
          </div>
        </form>
      `);
      $("#close-modal").onclick = closeModal;
      $("#edit-cat-form").onsubmit = async (ev) => {
        ev.preventDefault();
        const fd = new FormData(ev.target);
        await api(`/api/categories/${cat.id}`, {
          method: "PUT",
          body: {
            name: fd.get("name"),
            icon: fd.get("icon"),
            color: fd.get("color"),
            monthly_budget: parseAmount(fd.get("monthly_budget")),
          },
        });
        closeModal();
        toast("Categoria atualizada.");
        await render();
      };
    };
  });
}

async function renderBudgets(view) {
  const data = await api(`/api/dashboard?month=${state.month}`);
  const cats = state.meta.categories;
  view.innerHTML = `
    <article class="card" style="margin-bottom:16px">
      <div class="field">
        <label>Pesquisar orçamentos</label>
        <input id="list-q" placeholder="Nome da categoria" value="${escapeHtml(state.listQuery.orcamentos)}" />
      </div>
    </article>
    <article class="card" style="margin-bottom:16px">
      <h2>Orçamento de ${escapeHtml(state.meta.profile.name)} em ${monthLabel(state.month)}</h2>
      <p>Gasto atual: <strong>${money(data.total)}</strong> ${data.monthly_budget ? "de " + money(data.monthly_budget) : ""}</p>
      <form id="budget-geral" class="form">
        <div class="field"><label>Teto mensal geral</label><input name="monthly_budget" value="${state.meta.monthly_budget || ""}" /></div>
        <button class="btn primary" type="submit">Salvar orçamento geral</button>
      </form>
    </article>
    <div class="cat-grid">
      ${cats.map((c) => {
        const spent = (data.by_category.find((x) => x.id === c.id) || {}).total || 0;
        const budget = Number(c.monthly_budget) || 0;
        const pct = budget ? Math.min(100, Math.round((spent / budget) * 100)) : 0;
        return `
          <article class="card" data-search="${escapeHtml(c.name)}">
            <strong>${escapeHtml(c.icon)} ${escapeHtml(c.name)}</strong>
            <p class="muted">${money(spent)} ${budget ? "de " + money(budget) : "sem teto"}</p>
            <div class="progress"><span style="width:${pct}%;background:${c.color}"></span></div>
            <form class="cat-budget inline-form" data-id="${c.id}" style="margin-top:10px">
              <input name="monthly_budget" value="${budget || ""}" placeholder="Teto" />
              <button class="btn" type="submit">Salvar</button>
            </form>
          </article>
        `;
      }).join("")}
    </div>
  `;
  const applyBudgetSearch = () => {
    const query = fold($("#list-q").value).trim();
    state.listQuery.orcamentos = $("#list-q").value;
    $$(".cat-grid .card").forEach((card) => {
      card.classList.toggle("hidden", Boolean(query) && !fold(card.dataset.search).includes(query));
    });
  };
  $("#list-q").oninput = applyBudgetSearch;
  applyBudgetSearch();
  $("#budget-geral").onsubmit = async (ev) => {
    ev.preventDefault();
    const monthly_budget = parseAmount(ev.target.monthly_budget.value);
    await api("/api/settings", { method: "PUT", body: { monthly_budget } });
    state.meta = await api("/api/meta");
    toast("Orçamento geral salvo.");
    await render();
  };
  $$(".cat-budget").forEach((form) => {
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      const cat = cats.find((c) => c.id === Number(form.dataset.id));
      await api(`/api/categories/${cat.id}`, {
        method: "PUT",
        body: {
          name: cat.name,
          color: cat.color,
          icon: cat.icon,
          monthly_budget: parseAmount(form.monthly_budget.value),
        },
      });
      state.meta = await api("/api/meta");
      toast("Orçamento da categoria salvo.");
      await render();
    };
  });
}

async function renderRecurring(view) {
  const items = await api("/api/recurring");
  view.innerHTML = `
    <article class="card" style="margin-bottom:16px">
      <h2>Nova conta recorrente</h2>
      <form class="form" id="rec-form">
        <div class="field"><label>Descrição</label><input name="description" required placeholder="Ex.: Aluguel, Netflix, internet" /></div>
        <div class="form-row">
          <div class="field"><label>Valor</label><input name="amount" required /></div>
          <div class="field"><label>Dia do mês</label><input type="number" min="1" max="28" name="day_of_month" value="5" /></div>
        </div>
        <div class="form-row">
          <div class="field"><label>Categoria</label><select name="category_id"><option value="">Sugerir automaticamente</option>${categoryOptions()}</select></div>
          <div class="field"><label>Pagamento</label><select name="payment_method">${paymentOptions("Débito")}</select></div>
        </div>
        <button class="btn primary" type="submit">Salvar recorrência</button>
      </form>
    </article>
    <article class="card">
      <h2>Contas cadastradas</h2>
      <div class="field" style="margin-bottom:12px">
        <label>Pesquisar recorrentes</label>
        <input id="list-q" placeholder="Descrição, categoria ou pagamento" value="${escapeHtml(state.listQuery.recorrentes)}" />
      </div>
      ${items.length ? `
        <div class="table-wrap wide"><table>
          <thead><tr><th>Descrição</th><th>Dia</th><th>Categoria</th><th>Valor</th><th></th></tr></thead>
          <tbody>
            ${items.map((r) => `
              <tr data-search="${escapeHtml(`${r.description} ${r.category_name || ""} ${r.payment_method}`)}">
                <td>${escapeHtml(r.description)}<div class="muted">${r.active ? "Ativa" : "Pausada"} · ${escapeHtml(r.payment_method)}</div></td>
                <td class="nowrap">${r.day_of_month}</td>
                <td class="nowrap">${escapeHtml(r.category_icon || "")} ${escapeHtml(r.category_name || "—")}</td>
                <td class="nowrap">${money(r.amount)}</td>
                <td class="row-actions">
                  <button class="btn ghost" data-toggle="${r.id}" data-active="${r.active}">${r.active ? "Pausar" : "Ativar"}</button>
                  <button class="btn danger" data-del-rec="${r.id}">Excluir</button>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table></div>
      ` : `<div class="empty">Nenhuma conta recorrente ainda.</div>`}
    </article>
  `;
  const applyRecSearch = () => {
    const query = fold($("#list-q")?.value).trim();
    state.listQuery.recorrentes = $("#list-q")?.value || "";
    $$("tbody tr[data-search]").forEach((row) => {
      row.classList.toggle("hidden", Boolean(query) && !fold(row.dataset.search).includes(query));
    });
  };
  if ($("#list-q")) {
    $("#list-q").oninput = applyRecSearch;
    applyRecSearch();
  }
  $("#rec-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    await api("/api/recurring", {
      method: "POST",
      body: {
        description: fd.get("description"),
        amount: parseAmount(fd.get("amount")),
        day_of_month: Number(fd.get("day_of_month")),
        category_id: fd.get("category_id") ? Number(fd.get("category_id")) : null,
        payment_method: fd.get("payment_method"),
      },
    });
    toast("Recorrência salva. Se o dia já passou, o lançamento do mês é criado.");
    await render();
  };
  $$("[data-del-rec]").forEach((btn) => {
    btn.onclick = async () => {
      if (!confirm("Excluir esta recorrência?")) return;
      await api(`/api/recurring/${btn.dataset.delRec}`, { method: "DELETE" });
      await render();
    };
  });
  $$("[data-toggle]").forEach((btn) => {
    btn.onclick = async () => {
      const item = items.find((r) => r.id === Number(btn.dataset.toggle));
      await api(`/api/recurring/${item.id}`, {
        method: "PUT",
        body: {
          description: item.description,
          amount: item.amount,
          category_id: item.category_id,
          payment_method: item.payment_method,
          day_of_month: item.day_of_month,
          notes: item.notes,
          active: !item.active,
        },
      });
      await render();
    };
  });
}

function renderConfig(view) {
  view.innerHTML = `
    <article class="card" style="margin-bottom:16px">
      <h2>Painel</h2>
      <form class="form" id="cfg-form">
        <div class="field"><label>Nome exibido</label><input name="display_name" value="${escapeHtml(state.meta.display_name)}" /></div>
        <div class="field"><label>Orçamento mensal geral</label><input name="monthly_budget" value="${state.meta.monthly_budget || ""}" /></div>
        <button class="btn primary" type="submit">Salvar</button>
      </form>
    </article>
    <article class="card" style="margin-bottom:16px">
      <h2>Senha</h2>
      <form class="form" id="pwd-form">
        <div class="field"><label>Senha atual</label><input type="password" name="current_password" required /></div>
        <div class="field"><label>Nova senha</label><input type="password" name="new_password" minlength="4" required /></div>
        <button class="btn primary" type="submit">Atualizar senha</button>
      </form>
    </article>
    <article class="card">
      <h2>Backup</h2>
      <p class="muted">Baixe o banco SQLite ou exporte o mês atual em CSV. Guarde o arquivo <code>data/financeiro.db</code> no Proxmox.</p>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <a class="btn" href="/api/backup">Baixar banco</a>
        <a class="btn" href="/api/export.csv?month=${state.month}">Exportar mês em CSV</a>
      </div>
    </article>
  `;
  $("#cfg-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    await api("/api/settings", {
      method: "PUT",
      body: {
        display_name: fd.get("display_name"),
        monthly_budget: parseAmount(fd.get("monthly_budget")),
      },
    });
    state.meta = await api("/api/meta");
    $("#brand-name").textContent = `${state.meta.display_name} · ${state.meta.profile.name}`;
    toast("Configurações salvas.");
  };
  $("#pwd-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    try {
      await api("/api/settings", {
        method: "PUT",
        body: {
          current_password: fd.get("current_password"),
          new_password: fd.get("new_password"),
        },
      });
      ev.target.reset();
      toast("Senha atualizada.");
    } catch (err) {
      toast(err.message);
    }
  };
}

function openModal(html) {
  const modal = $("#modal");
  modal.classList.remove("hidden");
  modal.innerHTML = `<div class="modal-card">${html}</div>`;
  modal.onclick = (ev) => { if (ev.target === modal) closeModal(); };
}

function closeModal() {
  $("#modal").classList.add("hidden");
  $("#modal").innerHTML = "";
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function drawDonut(canvas, items) {
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth || 320;
  const height = canvas.clientHeight || 240;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, width, height);
  const total = items.reduce((sum, i) => sum + Number(i.total), 0);
  const cx = width / 2;
  const cy = height / 2;
  const radius = Math.min(width, height) / 2 - 12;
  if (!total) {
    ctx.fillStyle = "#8aa0ab";
    ctx.textAlign = "center";
    ctx.fillText("Sem dados neste mês", cx, cy);
    return;
  }
  let angle = -Math.PI / 2;
  items.forEach((item) => {
    const slice = (Number(item.total) / total) * Math.PI * 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.fillStyle = item.color;
    ctx.arc(cx, cy, radius, angle, angle + slice);
    ctx.closePath();
    ctx.fill();
    angle += slice;
  });
  ctx.beginPath();
  ctx.fillStyle = "#ffffff";
  ctx.arc(cx, cy, radius * 0.58, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#1b2832";
  ctx.textAlign = "center";
  ctx.font = "700 16px Segoe UI, sans-serif";
  ctx.fillText(money(total), cx, cy + 4);
}

function drawBars(canvas, items) {
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth || 320;
  const height = canvas.clientHeight || 240;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, width, height);
  const max = Math.max(...items.map((i) => Number(i.total)), 1);
  const pad = 28;
  const barW = (width - pad * 2) / items.length - 10;
  items.forEach((item, idx) => {
    const h = ((height - 50) * Number(item.total)) / max;
    const x = pad + idx * ((width - pad * 2) / items.length);
    const y = height - 28 - h;
    ctx.fillStyle = "#1f6f64";
    ctx.fillRect(x, y, barW, h);
    ctx.fillStyle = "#5d6d7a";
    ctx.font = "12px Segoe UI, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(item.month.slice(5), x + barW / 2, height - 10);
  });
}

window.addEventListener("hashchange", () => {
  if (!$("#app").classList.contains("hidden")) render();
});
$("#month-input").addEventListener("change", (ev) => {
  state.month = ev.target.value;
  if (!$("#app").classList.contains("hidden")) render();
});
$("#logout-btn").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" });
  location.hash = "";
  await boot();
});
$("#menu-btn").addEventListener("click", () => $("#sidebar").classList.toggle("open"));

boot().catch((err) => {
  showGate(`<div class="gate-card"><h1>Financeiro</h1><p>${err.message}</p></div>`);
});
