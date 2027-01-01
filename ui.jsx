import React, { useState as state, useEffect as effect, useRef } from "react";
import { createRoot } from "react-dom/client";
import { Provenance, ImageUpload, ReviewDiff } from "@elemental-joinery/ui";
const fields = (f) => Object.fromEntries(new FormData(f));
const pic = (b, p, v = "small-v1") => "/api/media/" + b + "/" + p + "/" + v;
const brand = (
  <strong className="brand">
    <i aria-hidden="true">✳</i> Corkboard
  </strong>
);
function Field({ label, name, required = false, type = "text", ...opts }) {
  return (
    <label>
      {label}
      <input
        {...{ name, type, required }}
        maxLength={type === "password" ? 256 : 120}
        {...opts}
      />
    </label>
  );
}
function Credentials({ setup }) {
  return (
    <>
      {setup && (
        <Field name="code" label="Setup code from your server" required />
      )}
      <Field name="name" label="Username" autoComplete="username" required />
      <Field
        name="password"
        label="Password · 12 characters or more"
        type="password"
        minLength={12}
        required
      />
    </>
  );
}
function Modal({ close, children, title, error }) {
  const ref = useRef();
  effect(() => {
    let el = ref.current;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={close}>
      <div className="line">
        <h2>{title}</h2>
        <button aria-label="Close" onClick={close}>
          ×
        </button>
      </div>
      {children}
      <p role="alert">{error}</p>
    </dialog>
  );
}
function BoardCards({ items, spaces, visit, display }) {
  return (
    <div className="folders">
      {items.map((x) => (
        <button key={x.id} className="folder" onClick={() => visit(x.id)}>
          {x.cover ? (
            <img src={pic(x.id, x.cover)} alt="" />
          ) : (
            <span className="monogram" aria-hidden="true">
              {x.inbox ? "↓" : Array.from(x.title)[0]}
            </span>
          )}
          <span>
            <strong>{display(x)}</strong>
            {x.description && <small>{x.description}</small>}
            {x.space && !x.parent && (
              <small>
                {spaces.find((s) => s.id === x.space)?.title} ·{" "}
                {x.id.slice(0, 8)}
              </small>
            )}
          </span>
        </button>
      ))}
    </div>
  );
}
function App() {
  const [me, user] = state(null),
    [data, set] = state(null),
    [board, select] = state(""),
    [directory, listBoards] = state(false),
    heading = useRef(),
    [q, search] = state(""),
    [fav, star] = state(false),
    [mode, show] = state(""),
    [detail, focus] = state(null),
    [file, upload] = state(null),
    [error, warn] = state(""),
    [admin, manage] = state(null),
    [token, reveal] = state(""),
    [busy, wait] = state(false),
    seq = useRef(0),
    key = useRef();
  async function api(path, body, headers = {}) {
    let r = await fetch("/api/" + path, {
      method: body ? "POST" : "GET",
      headers: {
        "X-Cork": "1",
        "X-CSRF": me?.csrf || "",
        "Content-Type": "application/json",
        ...headers,
      },
      body: body instanceof File ? body : JSON.stringify(body),
    });
    if (!r.ok) {
      if (r.status === 401 && me?.csrf) location.reload();
      throw Error(
        {
          401: "Check your sign-in details or setup code.",
          403: "Permission denied. Refresh to check access.",
          409: "That name or change conflicts with an existing record.",
          422: "Check your fields, link or image format.",
          429: "Please wait a moment before retrying.",
        }[r.status] || "Couldn’t complete this request. Try again.",
      );
    }
    return r.json();
  }
  async function run(fn) {
    warn("");
    wait(true);
    try {
      await fn();
    } catch (e) {
      warn(e.message);
    } finally {
      wait(false);
    }
  }
  async function load(more = false) {
    const id = ++seq.current;
    let res = await api("do/browse", {
      board,
      q,
      favorites: fav,
      offset: more ? data.pins.length : 0,
    });
    res.forBoard = board;
    if (id === seq.current)
      set(more ? { ...res, pins: [...data.pins, ...res.pins] } : res);
  }
  effect(() => {
    run(async () => {
      let r = await fetch("/api/me");
      user(r.status === 401 ? {} : await r.json());
    });
  }, []);
  effect(() => {
    if (!me?.csrf) return;
    let timer = setTimeout(() => run(() => load()), 160);
    return () => {
      clearTimeout(timer);
      seq.current++;
    };
  }, [me, board, q, fav]);
  function open(m = "") {
    key.current = crypto.randomUUID();
    warn("");
    show(m);
    upload(null);
    reveal("");
  }
  const close = () => open();
  function filter(b = "", f = false, index = false) {
    listBoards(index);
    requestAnimationFrame(() => {
      heading.current?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    });
    select(b);
    star(f);
    search("");
    close();
  }
  async function save(op, obj, img) {
    let h = { "Idempotency-Key": key.current };
    if (img) {
      h["Content-Type"] = "application/octet-stream";
      h["X-Pin"] = btoa(
        Array.from(new TextEncoder().encode(JSON.stringify(obj)), (x) =>
          String.fromCharCode(x),
        ).join(""),
      );
    }
    let r = await api(img ? "upload" : "do/" + op, img || obj, h);
    if (op === "board" || op === "pin") {
      const target = op === "board" ? r.result.id : obj.board;
      filter(target);
      if (target !== board || q || fav) return;
    } else close();
    await load();
  }
  function form(fn) {
    return (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      run(() => fn(fields(form), form));
    };
  }
  if (!me) return <main role="status">{error || "Opening your library…"}</main>;
  if (!me.csrf)
    return (
      <main className="login">
        {brand}
        <h1>{me.setup ? "Start your collection" : "Welcome back"}</h1>
        <p>One private place for images, links and notes.</p>
        <form
          onSubmit={form(async (obj) => {
            await api("login", obj);
            location.reload();
          })}
        >
          <Credentials setup={me.setup} />
          <button disabled={busy} className="primary">
            {me.setup ? "Create owner account" : "Sign in"}
          </button>
        </form>
        <p role="alert">{error}</p>
      </main>
    );
  if (!data) return <main role="status">{error || "Gathering pins…"}</main>;
  const { boards, spaces, pins, more } = data;
  const active = boards.find((b) => b.id === board);
  const ancestor = (x) => boards.find((y) => y.id === x?.parent);
  const parent = ancestor(active);
  const canNest = active && me.owner && !active.inbox && !active.parent;
  const children = active ? boards.filter((x) => x.parent === board) : [];
  const showChildren = children.length > 0 && !q;
  const titles = new Map();
  const titleKey = (x) => [x.parent || "", x.title].join("/");
  for (const x of boards)
    titles.set(titleKey(x), (titles.get(titleKey(x)) || 0) + 1);
  const display = (x) =>
    titles.get(titleKey(x)) > 1 ? x.title + " · " + x.id.slice(0, 8) : x.title;
  const label = (x) =>
    x.parent ? display(ancestor(x)) + " / " + display(x) : display(x);
  function grantLabel(id) {
    const target = boards.find((x) => x.id === id);
    const name = target
      ? label(target)
      : spaces.find((x) => x.id === id)?.title;
    return (
      (target ? "Board" : "Space") +
      " · " +
      (name || "Unknown") +
      " · " +
      id.slice(0, 8)
    );
  }
  const options = boards.map((b) => (
    <option key={b.id} value={b.id}>
      {b.id.slice(0, 8)} · {label(b)} ·{" "}
      {spaces.find((s) => s.id === b.space)?.title}
    </option>
  ));
  const where = (
    <label>
      Board
      <select
        name="board"
        required
        defaultValue={mode === "New pin" ? board : ""}
      >
        <option disabled value="">
          Choose a board
        </option>
        {options}
      </select>
    </label>
  );
  const spaceOptions = spaces.map((s) => (
    <option key={s.id} value={s.id}>
      {s.id.slice(0, 8)} · {s.title}
    </option>
  ));
  const p = detail,
    b = p?.boards[0];
  const act = (op, x = {}) =>
    run(() => save(op, { board: b, pin: p.id, ...x }));
  return (
    <main>
      <header>
        {brand}
        <input
          type="search"
          aria-label="Search pins"
          placeholder={
            active
              ? "Search this board’s pins"
              : "Search titles, sources, notes and tags"
          }
          value={q}
          onChange={(e) => {
            listBoards(false);
            search(e.target.value);
          }}
        />
        <button className="primary" onClick={() => open("New pin")}>
          ＋ Add pin
        </button>
        <button onClick={() => open("Account")}>{me.name}</button>
      </header>
      <nav aria-label="Library">
        <button
          aria-pressed={!directory && !board && !fav}
          onClick={() => filter()}
        >
          Recent
        </button>
        <button aria-pressed={fav} onClick={() => filter("", true)}>
          ♡ Favorites
        </button>
        <button
          aria-pressed={directory}
          onClick={() => filter("", false, true)}
        >
          Boards
        </button>
        {me.owner && (
          <button onClick={() => open("New board")}>＋ Board</button>
        )}
      </nav>
      {active && (
        <nav aria-label="Breadcrumb" className="crumb">
          <button onClick={() => filter("", false, true)}>All boards</button>
          {parent && (
            <>
              <span aria-hidden="true">/</span>
              <button onClick={() => filter(parent.id)}>
                {display(parent)}
              </button>
            </>
          )}
          <span aria-hidden="true">/</span>
          <span aria-current="page">{display(active)}</span>
        </nav>
      )}
      <div className="line titlebar">
        <h1 ref={heading} tabIndex={-1}>
          {directory
            ? "Boards"
            : active?.title ||
              (q ? "Search results" : fav ? "Favorites" : "All pins")}
        </h1>
        {active && <a href={"/api/export/" + board}>Export board ↓</a>}
        {directory && me.owner && (
          <button onClick={() => open("New space")}>＋ Private space</button>
        )}
      </div>
      {active && (
        <p>
          {active.description && active.description + " · "}By {active.creator}
        </p>
      )}
      {!mode && <p role="alert">{error}</p>}
      {directory ? (
        <BoardCards
          items={boards.filter((x) => !x.parent)}
          spaces={spaces}
          visit={filter}
          display={display}
        />
      ) : data.forBoard !== board ? (
        <p role="status">Opening board…</p>
      ) : (
        <>
          {!q && (showChildren || canNest) && (
            <section className="subboards" aria-label="Subboards">
              <div className="line">
                {showChildren && <h2>Subboards</h2>}
                {canNest && (
                  <button onClick={() => open("New subboard")}>
                    ＋ Subboard
                  </button>
                )}
              </div>
              {showChildren && (
                <BoardCards
                  items={children}
                  spaces={spaces}
                  visit={filter}
                  display={display}
                />
              )}
            </section>
          )}
          {active && (q || showChildren) && (
            <h2>{q ? "Matching pins" : "Pins on this board"}</h2>
          )}
          {!pins.length ? (
            showChildren ? (
              <p>Use Add pin to save directly here.</p>
            ) : (
              <section className="empty">
                <span>✳</span>
                <h2>
                  {q
                    ? "No matching pins"
                    : fav
                      ? "Save your favorites"
                      : "A little room for ideas"}
                </h2>
                <p>
                  {q
                    ? "Try a different word."
                    : fav
                      ? "Use the heart on any pin to keep it here."
                      : "Pin a sketch, a link or a thought to get started."}
                </p>
                <button
                  className="primary"
                  onClick={() =>
                    q ? search("") : fav ? filter() : open("New pin")
                  }
                >
                  {q
                    ? "Clear search"
                    : fav
                      ? "See recent pins"
                      : "Add a first pin"}
                </button>
              </section>
            )
          ) : (
            <div className="grid">
              {pins.map((item) => (
                <article key={item.id}>
                  <button
                    className="tile"
                    onClick={() => {
                      focus(item);
                      open("Pin details");
                    }}
                  >
                    {item.image ? (
                      <img
                        loading="lazy"
                        src={pic(item.boards[0], item.id)}
                        alt={item.description || ""}
                      />
                    ) : (
                      <div className="paper">
                        <small>{item.url ? "↗  SAVED LINK" : "✎  NOTE"}</small>
                        <div>
                          {item.note ||
                            item.description ||
                            item.url ||
                            item.title}
                        </div>
                      </div>
                    )}
                    <h3>{item.title}</h3>
                    <small>
                      {item.origin}
                      {!!item.approved && " · Approved"}
                      {!!item.favorite && " · ♥"}
                    </small>
                  </button>
                </article>
              ))}
            </div>
          )}
          {more && (
            <button disabled={busy} onClick={() => run(() => load(true))}>
              More pins
            </button>
          )}
        </>
      )}
      {mode && (
        <Modal key={mode} title={mode} close={close} error={error}>
          {["New pin", "New board", "New subboard", "New space"].includes(
            mode,
          ) && (
            <form
              onSubmit={form((obj) =>
                mode === "New subboard"
                  ? save("board", {
                      ...obj,
                      space: active.space,
                      parent: board,
                    })
                  : save(mode.split(" ")[1], obj, file),
              )}
            >
              {mode === "New subboard" && <p>Inside {display(active)}</p>}
              {mode === "New pin" && (
                <>
                  {where}
                  <ImageUpload upload={upload} />
                  {file?.name}
                </>
              )}
              {mode === "New board" && (
                <label>
                  Space
                  <select name="space" required defaultValue="">
                    <option disabled value="">
                      Choose a space
                    </option>
                    {spaceOptions}
                  </select>
                </label>
              )}
              <Field label="Title" name="title" required />
              {mode !== "New space" && (
                <Field
                  label="Description"
                  name="description"
                  maxLength={1000}
                />
              )}
              {mode === "New pin" && (
                <>
                  <label>
                    Notes
                    <textarea name="note" maxLength={1000} />
                  </label>
                  <Field
                    label="Link · saved without fetching"
                    name="url"
                    type="url"
                    maxLength={1000}
                  />
                  <Field label="Credit or source" name="source" />
                  <Field
                    label="Tags"
                    name="tags"
                    placeholder="architecture, Googie"
                  />
                </>
              )}
              <button className="primary" disabled={busy}>
                Save
              </button>
            </form>
          )}
          {mode === "Pin details" && (
            <>
              {p.image && (
                <img
                  src={pic(b, p.id, "large-v1")}
                  alt={p.description || p.title}
                />
              )}
              <h2>{p.title}</h2>
              <Provenance source={p.origin + " · " + p.creator} />
              <p>{p.description}</p>
              <p>{p.note}</p>
              <p>{p.source}</p>
              <p>{p.tags}</p>
              {p.url && (
                <p>
                  <button
                    onClick={() =>
                      window.open(p.url, "_blank", "noopener,noreferrer")
                    }
                  >
                    Open external link ↗ {p.url}
                  </button>
                </p>
              )}
              <button onClick={() => act("favorite", { value: !p.favorite })}>
                {p.favorite ? "♥ Unfavorite" : "♡ Favorite"}
              </button>
              {me.owner && (
                <button onClick={() => act("approve", { value: !p.approved })}>
                  {p.approved ? "Undo approval" : "Approve pin"}
                </button>
              )}
              {p.boards.map((id) => (
                <p key={id}>
                  {label(boards.find((x) => x.id === id))}{" "}
                  {me.owner && (
                    <button
                      onClick={() =>
                        confirm("Remove this pin from this board?") &&
                        act("remove", { board: id })
                      }
                    >
                      Remove
                    </button>
                  )}
                </p>
              ))}
              {me.owner && (
                <form
                  onSubmit={form((obj) =>
                    save("collect", { ...obj, pin: p.id }),
                  )}
                >
                  {where}
                  <button>Save to board</button>
                </form>
              )}
            </>
          )}
          {mode === "Account" && (
            <>
              {me.owner && (
                <>
                  <button onClick={() => open("Household login")}>
                    Household login
                  </button>
                  <button onClick={() => open("Agent access")}>
                    Agent access
                  </button>
                  <button
                    onClick={() =>
                      run(async () => {
                        manage(await api("manage"));
                        open("Access & review");
                      })
                    }
                  >
                    Access & review
                  </button>
                </>
              )}
              <button
                onClick={() =>
                  run(async () => {
                    await api("logout", {});
                    location.reload();
                  })
                }
              >
                Sign out
              </button>
            </>
          )}
          {mode === "Household login" && (
            <form
              onSubmit={form(async (obj) => {
                await api("invite", obj);
                open("Login created");
              })}
            >
              <p>
                Give one person read and add access to one board. Share the
                password privately.
              </p>
              {where}
              <Credentials />
              <button disabled={busy}>Create login</button>
            </form>
          )}
          {mode === "Agent access" &&
            (token ? (
              <>
                <p>Copy this token now. It expires in 30 days.</p>
                <textarea aria-label="Agent token" readOnly value={token} />
              </>
            ) : (
              <form
                onSubmit={form(async ({ name, resource }, f) =>
                  reveal(
                    (
                      await api("grant", {
                        name,
                        resource,
                        scopes: new FormData(f).getAll("scope"),
                      })
                    ).token,
                  ),
                )}
              >
                <Field name="name" label="Agent name" required />
                <label>
                  Read access
                  <select name="resource" required defaultValue="">
                    <option disabled value="">
                      Choose a grant
                    </option>
                    <optgroup label="One board">{options}</optgroup>
                    <optgroup label="Whole space including future boards">
                      {spaceOptions}
                    </optgroup>
                  </select>
                </label>
                {["add", "create", "propose"].map((s, i) => (
                  <label key={s}>
                    <input type="checkbox" name="scope" value={s} />
                    {
                      [
                        "Add pins",
                        "Create boards (whole space only)",
                        "Propose removals",
                      ][i]
                    }
                  </label>
                ))}
                <button disabled={busy}>Issue token</button>
              </form>
            ))}
          {mode === "Access & review" && (
            <>
              {!admin.access.length && !admin.pending.length && (
                <p>No grants or pending changes.</p>
              )}
              {admin.access.map((x) => (
                <p key={x.id}>
                  {x.name} · {x.scope} · {grantLabel(x.resource)} ·{" "}
                  {x.id.slice(0, 8)}{" "}
                  <button
                    onClick={() =>
                      confirm("Revoke access now?") &&
                      run(async () => {
                        await api("revoke", { id: x.id });
                        close();
                      })
                    }
                  >
                    Revoke
                  </button>
                </p>
              ))}
              {admin.pending.map((x) => (
                <ReviewDiff
                  key={x.id}
                  before={
                    x.pin +
                    " (" +
                    x.pin_id +
                    ") on " +
                    x.board +
                    " (" +
                    x.board_id +
                    ")"
                  }
                  after={"Remove from board · requested by " + x.agent}
                  decide={(accept) =>
                    run(() => save("review", { proposal: x.id, accept }))
                  }
                />
              ))}
            </>
          )}
        </Modal>
      )}
    </main>
  );
}
createRoot(document.getElementById("root")).render(<App />);
