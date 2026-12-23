---
name: browser
description: Use the Pi browser tool to open web pages, extract text, take screenshots, click, type, scroll, and automate workflows. Use when you need to access websites or web applications from Pi.
---

# Browser Skill

Ce skill est un aide-mémoire pour utiliser les outils `browser` dans l'environnement Pi.

---

## 1. Démarrer un navigateur

### Option A : lancer une nouvelle session (recommandé)

```typescript
await browser.action({
  action: "start",
  browserKey: "chrome",        // ou "edge", "firefox", "system"
  name: "ma-session",          // nom lisible de la session
  headless: true,              // false si tu veux voir la fenêtre
  executablePath: "/usr/bin/chromium", // chemin du binaire Chromium
  timeoutMs: 60000,
});
```

### Option B : attacher à une instance déjà lancée

Si Chromium tourne déjà avec le port de debug ouvert :

```typescript
await browser.action({
  action: "attach",
  endpoint: "http://localhost:9222",
  sessionId: "mon-attachement",
});
```

> 💡 Pour lancer Chromium manuellement avec debug port :
> ```bash
> chromium --headless --no-sandbox --remote-debugging-port=9222 --disable-gpu --disable-dev-shm-usage --user-data-dir=/tmp/chrome-test &
> ```

---

## 2. Gérer les onglets

```typescript
// Lister les onglets
await browser.action({ action: "tabs", sessionId: "session-1" });

// Créer un nouvel onglet
await browser.action({ action: "new_tab", sessionId: "session-1" });

// Sélectionner un onglet
await browser.action({ action: "select_tab", sessionId: "session-1", tabId: "tab-1" });

// Fermer un onglet
await browser.action({ action: "close_tab", sessionId: "session-1", tabId: "tab-1" });
```

---

## 3. Naviguer sur une page

```typescript
await browser.action({
  action: "navigate",
  sessionId: "session-1",
  tabId: "tab-1",
  url: "https://example.com",
  waitUntil: "networkidle2",   // "load" | "domcontentloaded" | "networkidle0" | "networkidle2"
});
```

---

## 4. Extraire le texte d'une page

```typescript
const result = await browser.action({
  action: "extract_text",
  sessionId: "session-1",
  tabId: "tab-1",
});
console.log(result);
```

---

## 5. Captures d'écran

```typescript
await browser.action({
  action: "screenshot",
  sessionId: "session-1",
  tabId: "tab-1",
  path: "/workspace/capture.png",   // fichier de sortie
  fullPage: true,                 // capture toute la page
});
```

---

## 6. Interactions avec la page

### Clic
```typescript
await browser.action({
  action: "click",
  sessionId: "session-1",
  tabId: "tab-1",
  selector: "button.submit",
});
```

### Saisie de texte
```typescript
await browser.action({
  action: "type",
  sessionId: "session-1",
  tabId: "tab-1",
  selector: "input[name='q']",
  text: "bonjour le monde",
  replace: true,   // remplacer le contenu existant
});
```

### Touche clavier
```typescript
await browser.action({
  action: "press",
  sessionId: "session-1",
  tabId: "tab-1",
  key: "Enter",
});
```

### Défilement
```typescript
await browser.action({
  action: "scroll",
  sessionId: "session-1",
  tabId: "tab-1",
  scrollY: 500,    // pixels vers le bas
});
```

### Attendre un élément
```typescript
await browser.action({
  action: "wait_for",
  sessionId: "session-1",
  tabId: "tab-1",
  selector: ".result-loaded",
  timeoutMs: 10000,
});
```

---

## 7. Inspecter la page

```typescript
await browser.action({
  action: "inspect",
  sessionId: "session-1",
  tabId: "tab-1",
  selector: "body",
});
```

---

## 8. Gérer les sessions

```typescript
// Lister les sessions ouvertes
await browser.action({ action: "sessions" });

// Arrêter une session
await browser.action({ action: "stop", sessionId: "session-1" });
```

---

## 9. Enregistrer et rejouer un workflow (automatisation)

```typescript
// Démarrer l'enregistrement
await browser.action({
  action: "workflow_record_start",
  workflowName: "mon-workflow",
});

// ... faire des actions (navigate, click, type, etc.) ...

// Arrêter l'enregistrement
await browser.action({
  action: "workflow_record_stop",
  workflowRecordingId: "mon-workflow",
  path: "/workspace/workflow-mon-workflow.json",
});

// Rejouer un workflow existant
await browser.action({
  action: "workflow_replay",
  workflowName: "mon-workflow",
});

// Lister les workflows
await browser.action({ action: "workflow_list" });
```

---

## 10. Résolution des problèmes courants

| Problème | Cause | Solution |
|----------|-------|----------|
| `Browser debugging endpoint did not become available` | Chromium ne démarre pas ou mauvais chemin | Vérifier `executablePath: "/usr/bin/chromium"` et ajouter `--no-sandbox --disable-dev-shm-usage` |
| `Failed to connect to socket /run/dbus/system_bus_socket` | dbus absent dans le conteneur | Erreur non bloquante, Chromium fonctionne quand même |
| `curl: command not found` | curl non installé | Utiliser `extract_text` depuis l'outil browser à la place de curl |
| Page blanche / timeout | Site bloque headless | Essayer `headless: false` ou ajouter un user-agent |

---

## 11. Exemple complet (ce qu'on vient de faire)

```typescript
// 1. Lancer Chromium manuellement (dans le terminal)
chromium --headless --no-sandbox --remote-debugging-port=9222 --disable-gpu --disable-dev-shm-usage --user-data-dir=/tmp/chrome-test &

// 2. Depuis Pi, attacher et naviguer
await browser.action({ action: "attach", endpoint: "http://localhost:9222", sessionId: "session-1" });
await browser.action({ action: "navigate", sessionId: "session-1", tabId: "tab-1", url: "https://example.com" });
await browser.action({ action: "extract_text", sessionId: "session-1", tabId: "tab-1" });
```

---

## 12. Commandes utiles dans le terminal

```bash
# Vérifier les navigateurs disponibles
browser list_browsers

# Vérifier les sessions ouvertes
browser sessions

# Lister les profils enregistrés
browser list_profiles

# Lister les workflows
workflow_list
```

---

📌 **Conseil :** Garde ce skill à portée de main. Quand tu dois accéder à une page web depuis Pi, suis l'ordre : `start` (ou `attach`) → `navigate` → `extract_text` / `click` / `type` → `screenshot` si besoin → `stop`.
