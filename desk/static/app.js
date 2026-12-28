const $ = (id) => document.getElementById(id);
const make = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
const money = (cents) => (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });
let key = "", invoices = [], current = null, actions = {}, person = "";

// Vendor text is untrusted, so it only ever reaches the page through textContent.
async function api(path, body) {
  const options = body === undefined ? {} : { method: "POST", body: JSON.stringify(body) };
  const response = await fetch(path, { ...options, headers: { "Content-Type": "application/json", ...(key && { "X-API-Key": key }) } });
  if (response.status === 401) {
    const entered = prompt("This server needs an API key.");
    if (entered) { key = entered; return api(path, body); }
  }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "The server could not do that.");
  return result;
}

async function refresh() {
  invoices = await api("invoices");
  const want = $("filter").value;
  const shown = invoices.filter((i) => want === "all" || (i.status === "open") === (want === "open"));
  $("list").replaceChildren(...(shown.length ? shown.map((i) => {
    const button = make("button");
    button.append(make("span", i.id), make("span", money(i.total_cents)), make("small", i.vendor), make("small", i.status === "open" ? "" : i.status));
    if (i.id === current) button.setAttribute("aria-current", "true");
    button.onclick = () => open(i.id);
    return button;
  }) : [make("p", "No invoices here.", "dim")]));
}

function fail(error) { $("case").append(make("p", error.message, "bad")); }

async function open(id) {
  current = id;
  try { show(await api(`invoices/${id}`)); await refresh(); } catch (error) { fail(error); }
}

function show({ invoice, case: state, events, decision }) {
  const box = $("case");
  box.replaceChildren(make("h2", `${invoice.id}, ${invoice.vendor_name}`),
    make("p", `${invoice.quantity} units at ${money(invoice.unit_cents)}, ${money(invoice.quantity * invoice.unit_cents)} in total. Order ${invoice.purchase_order}, vendor number ${invoice.vendor_number}, bank account ${invoice.bank_account}.`, "dim"));
  if (invoice.note) box.append(make("p", `Vendor's note: “${invoice.note}”`));
  if (decision) {
    const done = make("div", null, "proposal");
    done.append(make("strong", decision.action), make("p", `Decided by ${decision.person}. ${decision.reason}`));
    box.append(done);
  } else if (!state.waiting) {
    const start = make("button", "Investigate");
    start.onclick = async () => {
      start.disabled = true; start.textContent = "Investigating…";
      try { await api(`invoices/${invoice.id}/investigate`, {}); await open(invoice.id); } catch (error) { start.disabled = false; start.textContent = "Investigate"; fail(error); }
    };
    box.append(start);
  } else {
    const proposal = make("div", null, "proposal");
    proposal.append(make("strong", `Proposal: ${state.proposal.action}`), make("p", state.proposal.reason));
    box.append(proposal, form(invoice, state));
  }
  if (state.findings?.length) {
    const list = make("ul");
    state.findings.forEach((f) => list.append(make("li", f.text)));
    box.append(make("h3", "Findings"), list);
  }
  if (events.length) {
    const table = make("table"), top = make("tr"), wrap = make("div", null, "scroll");
    ["Agent", "Step", "Detail", "Time"].forEach((h) => top.append(make("th", h)));
    table.append(top);
    events.forEach((e) => { const line = make("tr"); [e.agent, e.event, e.detail, `${e.ms} ms`].forEach((v) => line.append(make("td", v))); table.append(line); });
    wrap.append(table);
    box.append(make("h3", "What the agents did"), wrap);
  }
}

function form(invoice, state) {
  const f = make("form"), select = make("select"), who = make("input"), why = make("input"), send = make("button", "Record decision");
  Object.entries(actions).forEach(([name, text]) => { const o = make("option", `${name}: ${text}`); o.value = name; select.append(o); });
  select.value = state.proposal.action;
  who.required = true; who.value = person; who.autocomplete = "name";
  const label = (text, control) => { const l = make("label", text); l.append(control); return l; };
  f.append(label("Your decision", select), label("Your name", who), label("Reason, needed if you change the proposal", why), send);
  f.onsubmit = async (event) => {
    event.preventDefault();
    person = who.value; send.disabled = true;
    try { await api(`invoices/${invoice.id}/decision`, { action: select.value, person, reason: why.value }); await open(invoice.id); } catch (error) { send.disabled = false; fail(error); }
  };
  return f;
}

$("filter").onchange = refresh;
api("health").then((h) => { actions = h.actions; $("brain").textContent = h.brain === "rules" ? "Running on rules, no model" : `Model: ${h.brain}`; return refresh(); }).catch(fail);
