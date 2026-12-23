# Pi Coding Agent — Docker

## 4. Construire et démarrer

### Prérequis

- Docker installé sur Zorin OS.
- Docker Compose disponible (`docker compose`).
- Le dépôt `MonBeaujardin` cloné sur le PC.
- Les fichiers `Dockerfile.pi` et `docker-compose.pi.yml` présents dans le sous-dossier `pi-docker`.

### Organisation des dossiers

L'organisation du projet doit être la suivante :

```text
MonBeaujardin/
├── pi-docker/
│   ├── Dockerfile.pi
│   └── docker-compose.pi.yml
├── main.py
├── requirements.txt
├── ...
└── .git/
```

Les sources de l'application restent dans `MonBeaujardin`.

Le dossier `pi-docker` contient les fichiers nécessaires à la construction et au démarrage de l'environnement Pi.

**Important :** dans `docker-compose.pi.yml`, le montage doit être :

```yaml
volumes:
  - ..:/workspace
  - pi_agent_home:/home/node/.pi/agent
```

Le chemin `..` permet de monter le dossier parent `MonBeaujardin` dans `/workspace` à l'intérieur du conteneur.

### 4.1. Se placer dans le dossier pi-docker

```bash
cd ~/MonBeaujardin/pi-docker
```

Adapter le chemin si le dépôt est installé ailleurs.

### 4.2. Construire l'image Docker

```bash
docker compose -f docker-compose.pi.yml build --no-cache
```

Cette commande construit l'environnement Pi avec :

- Node.js 24 ;
- Pi Coding Agent ;
- Chromium ;
- les outils nécessaires au fonctionnement de l'environnement.

### 4.3. Démarrer Pi

```bash
docker compose -f docker-compose.pi.yml run --rm pi
```

Pi démarre directement dans le terminal.

Le dossier de travail dans le conteneur est :

```text
/workspace
```

Il correspond au dossier `MonBeaujardin` sur Zorin OS. Pi peut donc accéder aux sources de l'application et modifier les fichiers du dépôt local.

### 4.4. Authentification OpenRouter

Dans Pi, lancer :

```text
/login
```

Choisir OpenRouter.

Si une authentification par clé API est proposée :

1. Créer une clé sur https://openrouter.ai/keys.
2. Copier la clé API.
3. La renseigner dans Pi.

Les paramètres et identifiants sont conservés dans le volume Docker :

```text
pi_agent_home
```

**Attention :** OpenRouter facture les requêtes selon le solde et les conditions de facturation du compte. Une clé API n'est pas un accès illimité.

### 4.5. Choisir le modèle par défaut

Dans Pi :

```text
/model
```

Sélectionner le modèle souhaité, puis utiliser `Ctrl + S` dans le sélecteur pour l'enregistrer comme modèle par défaut.

Le choix est conservé dans la configuration persistante de Pi.

### 4.6. Vérifier l'accès aux sources

Dans Pi, vérifier le contenu du répertoire :

```bash
ls -la /workspace
```

Les fichiers du dépôt `MonBeaujardin` doivent apparaître.

Pour vérifier également le chemin :

```bash
pwd
```

Le résultat attendu est :

```text
/workspace
```

### 4.7. Vérifier le navigateur

Si l'extension de pilotage du navigateur est installée et chargée dans Pi, lancer :

```text
/browser
```

Tester ensuite une navigation vers :

```text
https://github.com/xcs400/MonBeaujardin
```

### 4.8. Répertoire des captures d'écran

Si l'extension Puppeteer utilise le répertoire de captures configuré :

```text
.pi/.pi-puppeteer/artifacts/
```

Ce chemin est relatif à `/workspace`.

Sur Zorin OS, les captures sont donc accessibles dans :

```text
~/MonBeaujardin/.pi/.pi-puppeteer/artifacts/
```

### 4.9. Arrêter Pi

Dans le terminal Pi :

```text
/exit
```

Le conteneur temporaire est automatiquement supprimé grâce à l'option `--rm`.

Les données persistantes restent conservées dans le volume `pi_agent_home`.

### 4.10. Reprendre une ancienne conversation

Pour redémarrer Pi :

```bash
cd ~/MonBeaujardin/pi-docker
docker compose -f docker-compose.pi.yml run --rm pi
```

Dans Pi, utiliser :

```text
/resume
```

Cette commande permet de retrouver et reprendre une conversation précédente.

### 4.11. Reconstruire après une modification du Dockerfile

Depuis `pi-docker` :

```bash
docker compose -f docker-compose.pi.yml build --no-cache
```

Puis relancer :

```bash
docker compose -f docker-compose.pi.yml run --rm pi
```
ou ?
```bash
  cd /workspace/pi-docker                                                      
   docker build -t pi-with-python-skills -f Dockerfile.pi ..                    
                                                                                
   # 2. Lancer le conteneur                                                     
   docker run -it --rm \                                                        
     -v /workspace:/workspace \                                                 
     -v /home/node/.pi:/home/node/.pi \                                         
     pi-with-python-skills                                                      
                                 
  cd /workspace/pi-docker                                                      
   docker build -t pi-with-python-skills -f Dockerfile.pi ..                    
                                                                                
   # 2. Lancer le conteneur                                                     
   docker run -it --rm \                                                        
     -v /workspace:/workspace \                                                 
     -v /home/node/.pi:/home/node/.pi \                                         
     pi-with-python-skills                                                      
      ```                           

---

## Commandes rapides

| Opération | Commande |
|---|---|
| Aller dans pi-docker | `cd ~/MonBeaujardin/pi-docker` |
| Construire | `docker compose -f docker-compose.pi.yml build` |
| Démarrer | `docker compose -f docker-compose.pi.yml run --rm pi` |
| Reconstruire | `docker compose -f docker-compose.pi.yml build --no-cache` |
| Voir les images | `docker images` |
| Voir les volumes | `docker volume ls` |

## Important

- Ne pas modifier le Docker Compose de production pour utiliser Pi.
- Ne pas monter les bases SQLite de production dans le conteneur Pi.
- Le dossier `..` monté dans `/workspace` donne à Pi accès à l'ensemble du dépôt local.
- Vérifier les fichiers sensibles présents dans le dépôt avant de lancer Pi.
- Conserver le volume `pi_agent_home` pour préserver l'authentification, les paramètres et les sessions.
- Les modifications effectuées par Pi sont locales : elles ne modifient pas directement l'application en production.
- Vérifier les modifications de Pi avec Git avant tout déploiement sur Portainer.
- Ne pas publier les captures contenant des informations sensibles.
