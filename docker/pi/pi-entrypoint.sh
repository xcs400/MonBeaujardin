#!/bin/sh
# Prépare git dans le volume de l'agent (/home/node/.pi/agent), seul dossier persistant du home :
# identité et identifiants survivent ainsi aux mises à jour de la Stack. Tout se règle ensuite depuis le
# terminal web de Pi Web (git config --global ..., git clone https://...).
set -eu

config="${GIT_CONFIG_GLOBAL:-$HOME/.gitconfig}"
credentials="${PI_GIT_CREDENTIALS:-$HOME/.git-credentials}"
mkdir -p "$(dirname "$config")" "$(dirname "$credentials")"

if [ ! -f "$config" ]; then
    git config --file "$config" init.defaultBranch main
    git config --file "$config" credential.helper "store --file=$credentials"
fi
if [ ! -f "$credentials" ]; then
    : > "$credentials"
fi
chmod 600 "$credentials"

# Optionnel : identité des commits fournie par la Stack (sinon : git config --global user.name ... dans le terminal web)
if [ -n "${GIT_USER_NAME:-}" ]; then
    git config --file "$config" user.name "$GIT_USER_NAME"
fi
if [ -n "${GIT_USER_EMAIL:-}" ]; then
    git config --file "$config" user.email "$GIT_USER_EMAIL"
fi

exec "$@"
