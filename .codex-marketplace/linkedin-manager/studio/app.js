/* LinkedIn Manager Studio - offline-first dashboard and draft desk.
 *
 * Pure helpers (verifyLedger, summarise, encryptDrafts, decryptDrafts) are
 * exported for the Node test in tests/test_studio_assets.py; the DOM wiring
 * only runs in a browser.
 */
(function (root) {
  "use strict";

  var LEDGER_GENESIS = "0".repeat(64);

  function enc(text) {
    return new TextEncoder().encode(text);
  }

  function hex(buffer) {
    return Array.from(new Uint8Array(buffer))
      .map(function (b) { return b.toString(16).padStart(2, "0"); })
      .join("");
  }

  /* Recompute the ledger hash chain exactly as lib/approval_store.py does:
   * entry_hash = sha256(prev_hash + "|" + ts + "|" + event + "|" + detail_json)
   */
  async function verifyLedger(ledger) {
    var prev = LEDGER_GENESIS;
    for (var i = 0; i < ledger.length; i++) {
      var row = ledger[i];
      var digest = hex(await crypto.subtle.digest("SHA-256", enc(prev + "|" + row.ts + "|" + row.event + "|" + row.detail_json)));
      if (row.prev_hash !== prev || row.entry_hash !== digest) {
        return { ok: false, entries: ledger.length, first_bad_seq: row.seq,
                 message: "ledger entry " + row.seq + " does not match the hash chain" };
      }
      prev = row.entry_hash;
    }
    return { ok: true, entries: ledger.length, first_bad_seq: null, message: "ledger intact" };
  }

  function summarise(data) {
    var approvals = data.approvals || [];
    var dispatches = data.dispatches || [];
    var count = function (rows, state) { return rows.filter(function (r) { return r.state === state; }).length; };
    return {
      pendingApprovals: count(approvals, "pending"),
      consumedApprovals: count(approvals, "consumed"),
      expiredApprovals: count(approvals, "expired"),
      accepted: count(dispatches, "accepted"),
      failed: count(dispatches, "failed"),
      unknown: count(dispatches, "unknown"),
      totalDispatches: dispatches.length,
      ledgerEntries: (data.ledger || []).length
    };
  }

  function b64(buffer) {
    var bytes = new Uint8Array(buffer);
    var s = "";
    for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
    return btoa(s);
  }

  function unb64(text) {
    var raw = atob(text);
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  async function deriveKey(passphrase, salt, iterations) {
    var base = await crypto.subtle.importKey("raw", enc(passphrase), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey(
      { name: "PBKDF2", salt: salt, iterations: iterations, hash: "SHA-256" },
      base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]
    );
  }

  /* Passphrase-encrypted export: PBKDF2-SHA256 (150k iterations) + AES-GCM. */
  async function encryptDrafts(drafts, passphrase) {
    if (!passphrase) {
      return { v: 1, alg: "none", payload: drafts };
    }
    var salt = crypto.getRandomValues(new Uint8Array(16));
    var iv = crypto.getRandomValues(new Uint8Array(12));
    var key = await deriveKey(passphrase, salt, 150000);
    var cipher = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, key, enc(JSON.stringify(drafts)));
    return { v: 1, alg: "AES-GCM", kdf: "PBKDF2-SHA256", iterations: 150000,
             salt: b64(salt), iv: b64(iv), ciphertext: b64(cipher) };
  }

  async function decryptDrafts(blob, passphrase) {
    if (blob.alg === "none") return blob.payload;
    var key = await deriveKey(passphrase, unb64(blob.salt), blob.iterations || 150000);
    var plain = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: unb64(blob.iv) }, key, unb64(blob.ciphertext)
    );
    return JSON.parse(new TextDecoder().decode(plain));
  }

  var Studio = {
    verifyLedger: verifyLedger,
    summarise: summarise,
    encryptDrafts: encryptDrafts,
    decryptDrafts: decryptDrafts
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = Studio;
    return;
  }
  if (typeof document === "undefined") return;

  /* ------------------------------ browser ------------------------------ */

  var DB_NAME = "linkedin-manager-studio";
  var STORE = "drafts";

  function openDb() {
    return new Promise(function (resolve, reject) {
      var request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = function () {
        request.result.createObjectStore(STORE, { keyPath: "id" });
      };
      request.onsuccess = function () { resolve(request.result); };
      request.onerror = function () { reject(request.error); };
    });
  }

  async function withStore(mode, fn) {
    var db = await openDb();
    return new Promise(function (resolve, reject) {
      var tx = db.transaction(STORE, mode);
      var store = tx.objectStore(STORE);
      var request = fn(store);
      tx.oncomplete = function () { resolve(request && request.result); };
      tx.onerror = function () { reject(tx.error); };
    });
  }

  function listDrafts() {
    return withStore("readonly", function (s) { return s.getAll(); }).then(function (rows) { return rows || []; });
  }

  function saveDraft(draft) {
    draft.updated_at = new Date().toISOString();
    if (!draft.id) draft.id = "draft_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
    return withStore("readwrite", function (s) { return s.put(draft); }).then(function () { return draft; });
  }

  function deleteDraft(id) {
    return withStore("readwrite", function (s) { return s.delete(id); });
  }

  function el(tag, text, cls) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (cls) node.className = cls;
    return node;
  }

  function fillList(target, rows, render) {
    target.replaceChildren();
    if (!rows.length) {
      target.appendChild(el("li", "Nothing here yet.", "empty"));
      return;
    }
    rows.forEach(function (row) { target.appendChild(render(row)); });
  }

  async function loadData() {
    try {
      var response = await fetch("data.json", { cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      return await response.json();
    } catch (err) {
      return null;
    }
  }

  async function renderDashboard() {
    var data = await loadData();
    var status = document.getElementById("status");
    if (!data) {
      status.textContent = "No data.json yet. Run python3 scripts/export_studio.py, then reload.";
      return;
    }
    status.textContent = "Exported " + data.generated_at;
    var totals = summarise(data);
    document.getElementById("stat-pending").textContent = totals.pendingApprovals;
    document.getElementById("stat-accepted").textContent = totals.accepted;
    document.getElementById("stat-unknown").textContent = totals.unknown;
    document.getElementById("stat-ledger").textContent = totals.ledgerEntries;

    fillList(document.getElementById("approvals"), (data.approvals || []).filter(function (a) { return a.state === "pending"; }),
      function (a) {
        var li = el("li");
        li.appendChild(el("strong", a.kind + " -> " + a.account));
        li.appendChild(el("span", " " + a.approval_id + " - expires " + a.expires_at, "muted"));
        li.appendChild(el("p", (a.action && a.action.text ? a.action.text.slice(0, 160) : ""), "preview"));
        return li;
      });

    fillList(document.getElementById("dispatches"), data.dispatches || [], function (d) {
      var li = el("li");
      li.appendChild(el("strong", d.kind + " - " + d.state));
      li.appendChild(el("span", " " + d.dispatch_id + (d.provider_id ? " -> " + d.provider_id : ""), "muted"));
      if (d.error) li.appendChild(el("p", d.error, "preview"));
      return li;
    });

    var chain = await verifyLedger(data.ledger || []);
    var badge = document.getElementById("ledger-result");
    badge.textContent = chain.ok ? "Ledger intact (" + chain.entries + " entries)"
                                 : "LEDGER BROKEN at entry " + chain.first_bad_seq;
    badge.className = chain.ok ? "badge ok" : "badge bad";
  }

  async function renderDrafts() {
    var drafts = await listDrafts();
    fillList(document.getElementById("draft-list"), drafts, function (d) {
      var li = el("li");
      li.appendChild(el("strong", d.title || "(untitled)"));
      li.appendChild(el("span", " " + (d.updated_at || ""), "muted"));
      var actions = el("span", "", "actions");
      var edit = el("button", "Edit");
      edit.type = "button";
      edit.addEventListener("click", function () {
        document.getElementById("draft-title").value = d.title || "";
        document.getElementById("draft-body").value = d.body || "";
        document.getElementById("draft-id").value = d.id;
      });
      var del = el("button", "Delete");
      del.type = "button";
      del.addEventListener("click", async function () {
        await deleteDraft(d.id);
        await renderDrafts();
      });
      actions.appendChild(edit);
      actions.appendChild(del);
      li.appendChild(actions);
      return li;
    });
  }

  function download(name, text) {
    var blob = new Blob([text], { type: "application/json" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
  }

  function wire() {
    document.getElementById("draft-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      var id = document.getElementById("draft-id").value;
      var draft = {
        id: id || undefined,
        title: document.getElementById("draft-title").value,
        body: document.getElementById("draft-body").value,
        chars: document.getElementById("draft-body").value.length
      };
      await saveDraft(draft);
      document.getElementById("draft-form").reset();
      document.getElementById("draft-id").value = "";
      await renderDrafts();
    });

    document.getElementById("export-drafts").addEventListener("click", async function () {
      var passphrase = document.getElementById("passphrase").value;
      var blob = await encryptDrafts(await listDrafts(), passphrase);
      download("linkedin-drafts.json", JSON.stringify(blob, null, 2));
      document.getElementById("draft-status").textContent = passphrase
        ? "Exported, encrypted with your passphrase." : "Exported without encryption.";
    });

    document.getElementById("import-drafts").addEventListener("change", async function (event) {
      var file = event.target.files[0];
      if (!file) return;
      var blob = JSON.parse(await file.text());
      try {
        var drafts = await decryptDrafts(blob, document.getElementById("passphrase").value);
        for (var i = 0; i < drafts.length; i++) await saveDraft(drafts[i]);
        document.getElementById("draft-status").textContent = "Imported " + drafts.length + " draft(s).";
        await renderDrafts();
      } catch (err) {
        document.getElementById("draft-status").textContent = "Could not read that export: " + err.message;
      }
    });

    document.getElementById("refresh").addEventListener("click", renderDashboard);

    renderDashboard();
    renderDrafts();

    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("sw.js").catch(function () { /* offline shell is optional */ });
    }
  }

  document.addEventListener("DOMContentLoaded", wire);
})(typeof globalThis !== "undefined" ? globalThis : this);
