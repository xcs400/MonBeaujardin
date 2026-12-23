---
name: monbeaujardin
description: Lancer et utiliser l'application MonBeauJardin (DBGarden) depuis Pi. Couvre l'installation, le démarrage du serveur, l'accès via le navigateur et la gestion des tâches.
---

# MonBeauJardin Skill

Ce skill permet de lancer l'application **MonBeauJardin** (DBGarden — saisie et suivi de potager) depuis l'environnement Pi.

L'application est une application Python/NiceGUI qui tourne sur `http://localhost:8080`.

---

## 1. Première fois : installer l'environnement

L'application nécessite Python 3 et un environnement virtuel. Le script `install.sh` crée le venv et installe toutes les dépendances.

```bash
cd /workspace
bash scripts/install.sh
```

Ce script :
- Vérifie la présence de Python 3
- Crée `.venv` si nécessaire
- Installe les dépendances depuis `requirements.txt` (NiceGUI, pandas, streamlit, openpyxl, requests, beautifulsoup4, lxml)
- Lance l'application à la fin

---

## 2. Lancer l'application

Une fois l'installation effectuée, utilisez `lancer.sh` pour démarrer le serveur :

```bash
cd /workspace
bash scripts/lancer.sh
```

Ou avec un port personnalisé :

```bash
cd /workspace
bash scripts/lancer.sh --port 8080
```

L'application démarre sur `http://localhost:8080` (ou le port spécifié).

### Modes de lancement (depuis `main.py`)

```bash
# Navigateur local, http://localhost:8080 (défaut)
python main.py

# Fenêtre dédiée (nécessite pywebview)
python main.py --native

# Accessible depuis une tablette du réseau local
python main.py --lan
```

---

## 3. Accéder avec le navigateur Pi

Une fois l'application lancée, utilisez le [skill Browser](/home/node/.agents/skills/browser/SKILL.md) pour y accéder :

### Démarrer Chromium (si pas déjà fait)

```bash
chromium --headless --no-sandbox --remote-debugging-port=9222 --disable-gpu --disable-dev-shm-usage --user-data-dir=/tmp/chrome-dbg &
```

### Depuis Pi

```typescript
// Attacher à l'instance Chromium
await browser.action({
  action: "attach",
  endpoint: "http://localhost:9222",
  sessionId: "monbeaujardin-session",
});

// Naviguer vers l'application
await browser.action({
  action: "navigate",
  sessionId: "monbeaujardin-session",
  tabId: "tab-1",
  url: "http://localhost:8080/taches",
  waitUntil: "networkidle2",
});

// Extraire le texte de la page
await browser.action({
  action: "extract_text",
  sessionId: "monbeaujardin-session",
  tabId: "tab-1",
});

// Capture d'écran
await browser.action({
  action: "screenshot",
  sessionId: "monbeaujardin-session",
  tabId: "tab-1",
  path: "/workspace/monbeaujardin-screenshot.png",
  fullPage: true,
});
```

---

## 4. Vérifier que l'application tourne

```bash
# Vérifier le processus Python
ps aux | grep main.py | grep -v grep

# Vérifier le port (si netstat/ss disponible)
ss -tlnp 2>/dev/null | grep 8080 || netstat -tlnp 2>/dev/null | grep 8080
```

---

## 5. Dépannage courant

| Problème | Cause | Solution |
|----------|-------|----------|
| `Python 3 n'est pas installé` | Python absent du conteneur | Installer python3, python3-venv, python3-pip puis relancer `install.sh` |
| `.venv/bin/python introuvable` | Venv absent ou cassé | Relancer `bash scripts/install.sh` |
| `Modules absents` | Dépendances Python non installées | Relancer `bash scripts/install.sh` |
| `Erreur : des dépendances du venv sont incompatibles` | Dépendances en conflit | Relancer `bash scripts/install.sh` ou recréer le venv |
| Navigateur ne se connecte pas | Appli non lancée ou mauvais port | Vérifier que `main.py` tourne et que le port est 8080 |
| `Browser debugging endpoint did not become available` | Chromium pas lancé | Lancer Chromium avec `--remote-debugging-port=9222` avant d'attacher |

---

## 6. Exemple complet (première utilisation)

```bash
# 1. Installer Python si nécessaire (dans le conteneur)
# apt-get update && apt-get install -y python3 python3-venv python3-pip

# 2. Installer les dépendances de l'app
cd /workspace
bash scripts/install.sh

# 3. Lancer l'application (en arrière-plan)
bash scripts/lancer.sh &

# 4. Lancer Chromium avec debug port
chromium --headless --no-sandbox --remote-debugging-port=9222 --disable-gpu --disable-dev-shm-usage --user-data-dir=/tmp/chrome-dbg &

# 5. Depuis Pi, attacher et naviguer
await browser.action({ action: "attach", endpoint: "http://localhost:9222", sessionId: "mbj" });
await browser.action({ action: "navigate", sessionId: "mbj", tabId: "tab-1", url: "http://localhost:8080/taches" });
await browser.action({ action: "extract_text", sessionId: "mbj", tabId: "tab-1" });
await browser.action({ action: "screenshot", sessionId: "mbj", tabId: "tab-1", path: "/workspace/monbeaujardin.png", fullPage: true });
```

---

## 7. Structure du projet

```
/workspace/
├── main.py              # Point d'entrée NiceGUI
├── requirements.txt     # Dépendances Python
├── scripts/
│   ├── install.sh       # Installation (première fois)
│   └── lancer.sh        # Lancement de l'app
├── .venv/               # Environnement virtuel Python
├── monbeaujardin/       # Code source de l'application
├── data/                # Données de l'application
└── backups/             # Sauvegardes
```

---

📌 **Raccourci :** Pour forcer le chargement de ce skill depuis Pi : `/skill:monbeaujardin`
