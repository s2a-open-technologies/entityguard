#!/bin/sh
set -e

# Als root gestartet (Standard): Besitzer von /app/data korrigieren und auf den
# unprivilegierten Benutzer wechseln. Nötig, weil Volumes aus älteren Images
# (die als root liefen) root-eigene Dateien enthalten -> sonst "readonly database".
if [ "$(id -u)" = "0" ]; then
    find /app/data -xdev ! -user entityguard -exec chown -h entityguard:entityguard {} +
    # Per `group_add`/`--group-add` übergebene Gruppen (z. B. render für /dev/kfd bei ROCm)
    # beibehalten: `--init-groups` würde sie durch die Gruppen aus /etc/group ersetzen,
    # und torch.cuda.is_available() wäre ohne Zugriff auf /dev/kfd False. Gruppe 0 (root)
    # wird bewusst nicht übernommen.
    extra_groups="$(id -G | tr ' ' '\n' | grep -vx 0 | paste -sd, -)"
    if [ -n "$extra_groups" ]; then
        exec setpriv --reuid=entityguard --regid=entityguard \
            --groups "$(id -g entityguard),$extra_groups" \
            /usr/local/bin/docker-entrypoint.sh "$@"
    fi
    exec setpriv --reuid=entityguard --regid=entityguard --init-groups \
        /usr/local/bin/docker-entrypoint.sh "$@"
fi

# Schema/Seed-Daten bei jedem Start aktualisieren (Volume kann von älterem Image stammen)
alembic upgrade head

exec "$@"
