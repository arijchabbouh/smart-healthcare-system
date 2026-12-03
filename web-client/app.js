// Client web : tout passe par la gateway (/auth et /api), relayée par nginx.
"use strict";

const ONGLETS = {
  dossier: "Mon dossier", rdv: "Prendre rendez-vous", droits: "Mes droits et consentements", tableau: "Tableau de bord",
  telemetrie: "Télémétrie", cnam: "CNAM", workflow: "Workflow d'urgence", indicateurs: "Indicateurs", journal: "Journal d'accès", services: "Services",
};
let session = null;          // { access_token, role, username, patient_id }
let minuterie = null;        // rafraîchissement automatique de l'onglet affiché

const $ = (id) => document.getElementById(id);

// Échappe le texte avant de l'insérer en HTML (protection contre l'injection de code)
function esc(valeur) {
  const div = document.createElement("div");
  div.textContent = valeur ?? "";
  return div.innerHTML;
}
const badge = (texte) => `<span class="badge ${esc(texte)}">${esc(texte)}</span>`;
const badgeSource = (simulation) => (simulation ? badge("SIMULATION") : "CAPTEUR");
const INTERVENTIONS = {
  AMBULANCE: "Ambulance demandée au SAMU 190 (simulé)",
  CONSULTATION_URGENTE: "Consultation urgente (sous 4 h)",
  ORIENTATION_URGENCES: "Orientation vers les urgences (SAMU 190, simulé)",
};
const intervention = (code) => esc(INTERVENTIONS[code] ?? code);
const date = (iso) => new Date(iso).toLocaleString("fr-FR");

function tableau(colonnes, lignes) {
  if (!lignes.length) return "<p class='aide'>Aucune donnée.</p>";
  const tete = colonnes.map(([titre]) => `<th>${esc(titre)}</th>`).join("");
  const corps = lignes.map((l) => "<tr>" + colonnes.map(([, f]) => `<td>${f(l)}</td>`).join("") + "</tr>").join("");
  return `<div class="tableau"><table><thead><tr>${tete}</tr></thead><tbody>${corps}</tbody></table></div>`;
}

// ---------- Appels à la gateway ----------
async function api(chemin, options = {}) {
  const entetes = { ...(options.headers || {}) };
  if (session) entetes.Authorization = `Bearer ${session.access_token}`;
  if (options.json !== undefined) {
    entetes["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.json);
  }
  const reponse = await fetch(chemin, { ...options, headers: entetes });
  if (reponse.status === 401 && session) { deconnecter(); throw new Error("Session expirée"); }
  const type = reponse.headers.get("content-type") || "";
  const contenu = type.includes("json") ? await reponse.json() : await reponse.text();
  if (!reponse.ok) {
    const erreur = new Error(contenu.detail ? JSON.stringify(contenu.detail) : `Erreur ${reponse.status}`);
    erreur.statut = reponse.status;
    throw erreur;
  }
  return contenu;
}

async function graphql(requete, variables = {}) {
  const r = await api("/api/graphql", { method: "POST", json: { query: requete, variables } });
  if (r.errors) throw new Error(r.errors[0].message);
  return r.data;
}

// Affiche le résultat d'une fonction asynchrone dans un élément, ou l'erreur
async function remplir(id, fonction) {
  try { $(id).innerHTML = await fonction(); }
  catch (e) { $(id).innerHTML = `<p class="erreur">${esc(e.message)}</p>`; }
}

// ---------- Connexion ----------
$("form-connexion").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  try {
    session = await api("/auth/login", { method: "POST", json: { username: f.get("username"), password: f.get("password") } });
    sessionStorage.setItem("session", JSON.stringify(session));
    demarrer();
  } catch (err) {
    $("erreur-connexion").textContent = err.statut === 429
      ? "Trop d'essais : réessayez dans 5 minutes" : "Identifiants incorrects";
  }
});

function deconnecter() {
  session = null;
  sessionStorage.removeItem("session");
  clearInterval(minuterie);
  $("ecran-app").hidden = true; $("session").hidden = true; $("ecran-connexion").hidden = false;
}
$("deconnexion").addEventListener("click", deconnecter);

function demarrer() {
  $("ecran-connexion").hidden = true; $("ecran-app").hidden = false; $("session").hidden = false;
  $("qui").textContent = `${session.username} (${session.role})`;
  const permis = [...document.querySelectorAll("section[data-onglet]")]
    .filter((s) => s.dataset.roles.split(" ").includes(session.role))
    .map((s) => s.dataset.onglet);
  $("onglets").innerHTML = permis.map((o) => `<button data-o="${o}">${ONGLETS[o]}</button>`).join("");
  $("onglets").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => afficher(b.dataset.o)));
  afficher(permis[0]);
}

function afficher(onglet) {
  document.querySelectorAll("section[data-onglet]").forEach((s) => (s.hidden = s.dataset.onglet !== onglet));
  $("onglets").querySelectorAll("button").forEach((b) => b.classList.toggle("actif", b.dataset.o === onglet));
  clearInterval(minuterie);
  const charger = CHARGEURS[onglet];
  charger();
  if (["telemetrie", "workflow", "tableau", "indicateurs", "services"].includes(onglet)) minuterie = setInterval(charger, 3000);
}

// ---------- Onglets PATIENT (REST) ----------
async function chargerDossier() {
  const id = session.patient_id;
  remplir("profil", async () => {
    const p = await api(`/api/rest/patients/${id}`);
    const c = p.contact_urgence;
    const f = $("form-profil").elements;
    for (const nom of ["telephone", "email", "adresse", "gouvernorat"]) f[nom].value = p[nom] ?? "";
    f.contact_nom.value = c?.nom ?? ""; f.contact_lien.value = c?.lien ?? ""; f.contact_telephone.value = c?.telephone ?? "";
    const famille = p.medecin_famille ? (await api(`/api/rest/medecins/${p.medecin_famille}`)).nom : "aucun";
    return `<p><b>${esc(p.prenom)} ${esc(p.nom)}</b> (${esc(p.id)}), né(e) le ${esc(p.date_naissance)}<br>
            ${esc(p.telephone)} · ${esc(p.email)}<br>${esc(p.adresse)} (${esc(p.gouvernorat)})<br>
            Personne à prévenir : ${c ? `${esc(c.nom)} (${esc(c.lien)}), ${esc(c.telephone)}` : "non renseignée"}<br>
            Médecin de famille : ${esc(famille)}${p.parcours_coordonne ? " · parcours coordonné (filière privée)" : ""}</p>`;
  });
  remplir("ordonnances", async () => tableau(
    [["Date", (o) => esc(o.date)], ["Médecin", (o) => esc(o.medecin_id)], ["Médicaments", (o) => esc(o.medicaments.join(", "))]],
    await api(`/api/rest/patients/${id}/ordonnances`)));
  remplir("mes-rdv", async () => tableau(
    [["N°", (r) => r.id], ["Créneau", (r) => r.creneau_id], ["Motif", (r) => esc(r.motif)], ["Statut", (r) => badge(r.statut)],
     ["", (r) => annulable(r) ? `<button class="secondaire" onclick="annulerRdv(${r.id})">Annuler</button>` : ""]],
    await api("/api/rest/rendez-vous")));
}

// Un rendez-vous d'urgence n'est pas annulable par le patient (la gateway le refuse aussi)
const annulable = (r) => r.statut === "CONFIRME" && !r.urgence;

async function annulerRdv(id) {
  await api(`/api/rest/rendez-vous/${id}`, { method: "DELETE" });
  chargerDossier();
}

$("form-profil").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const corps = Object.fromEntries(["telephone", "email", "adresse", "gouvernorat"].map((n) => [n, f.get(n)]));
  if (f.get("contact_nom")) {
    corps.contact_urgence = { nom: f.get("contact_nom"), lien: f.get("contact_lien"), telephone: f.get("contact_telephone") };
  }
  try {
    await api(`/api/rest/patients/${session.patient_id}`, { method: "PUT", json: corps });
    alert("Coordonnées enregistrées");
    chargerDossier();
  } catch (err) { alert(err.message); }
});

// ---------- Droits et consentements (loi 2004-63) ----------
const CONSENTEMENTS = {
  telesurveillance: "Télésurveillance de mes constantes par mes médecins (décret 2022-318)",
  partage_dossier: "Partage de mon dossier avec les médecins que je consulte, en plus de mon médecin de famille",
};

async function chargerDroits() {
  remplir("consentements", async () => {
    const c = await api(`/api/rest/patients/${session.patient_id}/consentements`);
    return tableau([["Consentement", (x) => esc(CONSENTEMENTS[x.type] ?? x.type)],
                    ["Décision", (x) => badge(x.accorde ? "OK" : "REFUS")], ["Depuis le", (x) => date(x.date)],
                    ["", (x) => `<button class="secondaire" onclick="deciderConsentement('${x.type}', ${!x.accorde})">${x.accorde ? "Retirer" : "Accorder"}</button>`]],
                   c.actuels);
  });
}

async function deciderConsentement(type, accorde) {
  try {
    await api(`/api/rest/patients/${session.patient_id}/consentements/${type}`, { method: "PUT", json: { accorde } });
  } catch (e) { alert(e.message); }
  chargerDroits();
}

$("export").addEventListener("click", async () => {
  try {
    const donnees = await api(`/api/rest/patients/${session.patient_id}/export`);
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(new Blob([JSON.stringify(donnees, null, 2)], { type: "application/json" }));
    lien.download = `mes-donnees-${session.patient_id}.json`;
    lien.click();
    URL.revokeObjectURL(lien.href);
  } catch (e) { alert(e.message); }
});

async function chargerCreneaux() {
  remplir("creneaux", async () => {
    const creneaux = (await api(`/api/rest/creneaux?specialite=${$("specialite").value}`)).slice(0, 12);
    return tableau([["Date", (c) => date(c.debut)], ["Médecin", (c) => esc(c.medecin_id)],
                    ["", (c) => `<button onclick="reserver(${c.id})">Réserver</button>`]], creneaux);
  });
}
$("specialite").addEventListener("change", chargerCreneaux);

async function reserver(creneauId) {
  const motif = prompt("Motif du rendez-vous :", "Consultation de suivi");
  if (!motif) return;
  try {
    await api("/api/rest/rendez-vous", { method: "POST", json: { patient_id: session.patient_id, creneau_id: creneauId, motif } });
    alert("Rendez-vous confirmé");
    chargerCreneaux();
  } catch (e) { alert(e.message); }
}

// ---------- Onglets MEDECIN ----------
async function chargerTableau() {
  remplir("stats", async () => {
    const { statistiques: s } = await graphql("{ statistiques { nombrePatients fichesOuvertes fichesTotal patientsParRisque { cle nombre } } }");
    return `<p>${s.nombrePatients} patients · ${s.fichesOuvertes} fiche(s) ouverte(s) sur ${s.fichesTotal} ·
            ${s.patientsParRisque.map((r) => `${esc(r.cle)} : ${r.nombre}`).join(" · ")}</p>`;
  });
  remplir("patients", async () => {
    const { patients } = await graphql("{ patients { id nom prenom age service niveauRisque pathologies allergies groupeSanguin } }");
    return tableau([["Id", (p) => p.id], ["Patient", (p) => `${esc(p.prenom)} ${esc(p.nom)}`], ["Âge", (p) => p.age],
                    ["Service", (p) => esc(p.service)], ["Risque", (p) => badge(p.niveauRisque)],
                    ["Pathologies", (p) => esc(p.pathologies.join(", "))],
                    ["Allergies", (p) => (p.allergies.length ? badge("ATTENTION") + " " + esc(p.allergies.join(", ")) : "aucune")],
                    ["Groupe", (p) => esc(p.groupeSanguin)]], patients);
  });
  remplir("fiches", async () => {
    const { fichesUrgence } = await graphql(`{ fichesUrgence { id workflowId patientId alerteMessage intervention
        detailsIntervention priseEnCharge simulation statut creeLe } }`);
    return tableau([["N°", (f) => f.id], ["Source", (f) => badgeSource(f.simulation)], ["Date", (f) => date(f.creeLe)], ["Patient", (f) => esc(f.patientId)],
                    ["Alerte", (f) => esc(f.alerteMessage)], ["Intervention", (f) => `${intervention(f.intervention)}<br><small>${esc(f.detailsIntervention)}</small>`],
                    ["Prise en charge", (f) => esc(f.priseEnCharge)], ["Statut", (f) => badge(f.statut)],
                    ["", boutonFiche]], fichesUrgence);
  });
}

// Étape suivante d'une fiche ; une fiche clôturée n'a plus de bouton
const ETAPES_FICHE = { OUVERTE: ["PRISE_EN_CHARGE", "Prendre en charge"], PRISE_EN_CHARGE: ["CLOTUREE", "Clôturer"] };

function boutonFiche(f) {
  if (!ETAPES_FICHE[f.statut]) return "";
  const [suivant, texte] = ETAPES_FICHE[f.statut];
  return `<button onclick="changerStatutFiche(${f.id}, '${suivant}')">${texte}</button>`;
}

async function changerStatutFiche(id, statut) {
  try {
    await graphql("mutation($id: Int!, $s: StatutFiche!) { changerStatutFiche(id: $id, statut: $s) { id } }", { id, s: statut });
  } catch (e) { alert(e.message); }
  chargerTableau();
}

async function chargerTelemetrie() {
  const id = $("patient-telemetrie").value;
  remplir("mesures", async () => tableau(
    [["Heure", (m) => date(m.horodatage)], ["FC (bpm)", (m) => m.frequence_cardiaque], ["SpO2 (%)", (m) => m.spo2],
     ["Tension", (m) => `${m.tension_systolique}/${m.tension_diastolique}`], ["T (°C)", (m) => m.temperature],
     ["Chute", (m) => (m.chute_detectee ? badge("CRITIQUE") : "")]],
    await api(`/api/telemetrie/${id}/mesures?limite=8`)));
  remplir("alertes", async () => tableau(
    [["Heure", (a) => date(a.horodatage)], ["Patient", (a) => esc(a.patient_id)], ["Niveau", (a) => badge(a.niveau)], ["Message", (a) => esc(a.message)]],
    await api("/api/telemetrie/alertes?limite=10")));
}
$("patient-telemetrie").addEventListener("change", chargerTelemetrie);

// SOAP : on construit l'enveloppe XML ; la gateway y ajoute l'en-tête WS-Security
$("form-cnam").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const requete = `<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:cnam="http://cnam.sante.tn/dpi">
  <soapenv:Body>
    <cnam:verifierDroitsCNAM>
      <cnam:identifiantPatient>${esc(f.get("patient"))}</cnam:identifiantPatient>
      <cnam:lettreCle>${esc(f.get("lettre"))}</cnam:lettreCle>
      <cnam:coefficient>${Number(f.get("coefficient"))}</cnam:coefficient>
      <cnam:lieAPCI>${f.has("lie-apci")}</cnam:lieAPCI>
    </cnam:verifierDroitsCNAM>
  </soapenv:Body>
</soapenv:Envelope>`;
  const reponse = await fetch("/api/soap", { method: "POST", body: requete,
    headers: { "Content-Type": "text/xml", Authorization: `Bearer ${session.access_token}` } });
  const xml = await reponse.text();
  $("xml-cnam").textContent = `--- Requête (envoyée à la gateway) ---\n${requete}\n\n--- Réponse ---\n${xml}`;
  const doc = new DOMParser().parseFromString(xml, "text/xml");
  const champ = (nom) => doc.getElementsByTagNameNS("*", nom)[0]?.textContent ?? "";
  $("resultat-cnam").innerHTML = champ("faultstring")
    ? `<p class="erreur">${esc(champ("faultstring"))}</p>`
    : `<p>${badge(champ("droitsOuverts") === "true" ? "OK" : "REFUS")} ${esc(champ("motif"))}<br>
       Acte : ${esc(champ("montantActe"))} DT · Taux : ${esc(champ("tauxPriseEnCharge"))} % ·
       Remboursé : <b>${esc(champ("montantRembourse"))} DT</b> · Fin des droits : ${esc(champ("dateFinDroits"))}</p>`;
});

$("form-simulation").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  try {
    await api("/api/orchestrateur/workflows/simuler", { method: "POST",
      json: { patient_id: f.get("patient_id"), type_alerte: f.get("type_alerte"), valeur: Number(f.get("valeur")) } });
    chargerWorkflows();
  } catch (err) { alert(err.message); }
});

async function chargerWorkflows() {
  remplir("workflows", async () => tableau(
    [["Id", (w) => esc(w.id)], ["Source", (w) => badgeSource(w.source === "SIMULATION")], ["Patient", (w) => esc(w.patient_id)],
     ["Alerte", (w) => esc(w.alerte_message)
       + (w.alertes_suivantes.length ? `<br><small>+ ${w.alertes_suivantes.length} alerte(s) rattachée(s)</small>` : "")], ["Statut", (w) => badge(w.statut)],
     ["Régulation SAMU 190 (simulée)", (w) => w.regulations.map((r) =>
        `${date(r.heure)} : ${esc(r.decision)}`).join("<br>")],
     ["Étapes", (w) => w.etapes.map((e) => `${badge(e.statut)} ${esc(e.protocole)} ${esc(e.operation)} (${e.duree_ms} ms)
        <small>${esc(e.detail)}</small>`).join("<br>")],
     ["Prise en charge", (w) => esc(w.prise_en_charge)]],
    await api("/api/orchestrateur/workflows")));
}

// ---------- Onglets ADMIN ----------
async function chargerIndicateurs() {
  remplir("indicateurs", async () => {
    const s = await api("/api/admin/statistiques");
    return tableau([["Indicateur", ([nom]) => esc(nom)], ["Nombre", ([, n]) => n ?? "indisponible"]],
      [["Médecins", s.medecins], ["Créneaux libres", s.creneaux_libres],
       ["Rendez-vous confirmés", s.rendez_vous_confirmes], ["Workflows d'urgence", s.workflows_urgence]]);
  });
}

async function chargerJournal() {
  remplir("journal", async () => {
    const filtres = [...new FormData($("form-journal"))].map(([nom, v]) => [nom, v.trim()]).filter(([, v]) => v);
    const lignes = await api(`/api/admin/journal?${new URLSearchParams(filtres)}`);
    return tableau([["Date", (l) => date(l.date)], ["Identifiant", (l) => esc(l.identifiant ?? "anonyme")],
                    ["Rôle", (l) => esc(l.role)], ["Méthode", (l) => esc(l.methode)], ["Chemin", (l) => esc(l.chemin)],
                    ["Patient(s)", (l) => esc(l.patients.join(", "))], ["Code", (l) => l.code],
                    ["X-Request-ID", (l) => esc(l.request_id)]], lignes);
  });
}
$("form-journal").addEventListener("submit", (e) => { e.preventDefault(); chargerJournal(); });

async function chargerServices() {
  remplir("etat-services", async () => {
    const etat = await api("/health");
    return tableau([["Service", ([n]) => esc(n)], ["État", ([, s]) => badge(s)]], Object.entries(etat.services));
  });
}

const CHARGEURS = {
  dossier: chargerDossier, rdv: chargerCreneaux, droits: chargerDroits, tableau: chargerTableau, telemetrie: chargerTelemetrie,
  cnam: () => {}, workflow: chargerWorkflows, indicateurs: chargerIndicateurs, journal: chargerJournal, services: chargerServices,
};

// Reprendre la session après un rechargement de la page
try { session = JSON.parse(sessionStorage.getItem("session")); } catch { session = null; }
if (session) demarrer();
