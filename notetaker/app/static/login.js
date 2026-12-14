"use strict";
const $ = (s) => document.querySelector(s);
let creating = false;

async function post(path, body) {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) { let m = "Something went wrong."; try { m = (await res.json()).detail || m; } catch {} throw new Error(m); }
}

(async () => {
  const state = await (await fetch("/api/auth/state")).json();
  creating = !state.pin_set;
  $("#intro").textContent = creating
    ? "Welcome! Choose a PIN (6–12 digits). You'll use it to open Notetaker on your laptop and phone."
    : "Enter your PIN.";
  $("#pinLabel").textContent = creating ? "Choose a PIN" : "PIN";
  $("#pin2Row").hidden = !creating;
  $("#pin").autocomplete = creating ? "new-password" : "current-password";
  $("#go").textContent = creating ? "Save PIN and continue" : "Sign in";
  $("#pinForm").hidden = false;
  $("#pin").focus();
})();

$("#pinForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const pin = $("#pin").value.trim();
  $("#msg").textContent = "";
  if (!/^\d{6,12}$/.test(pin)) { $("#msg").textContent = "Use 6 to 12 digits (numbers only)."; return; }
  if (creating && pin !== $("#pin2").value.trim()) { $("#msg").textContent = "The two PINs don't match."; return; }
  $("#go").disabled = true;
  try {
    await post(creating ? "/api/auth/setup" : "/api/auth/login", { pin });
    location.href = "/";
  } catch (err) { $("#msg").textContent = err.message; $("#go").disabled = false; }
});
