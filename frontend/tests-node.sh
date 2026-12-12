#!/usr/bin/env bash
# Tests unitaires joués sous Node (sans navigateur) : `bash tests-node.sh`.
# Chaque `*.spec.ts` de src/ (sauf ceux d'Angular, il n'y en a pas) est assemblé par esbuild,
# dépendances laissées en dehors (résolues dans node_modules), puis joué par `node --test`.
set -euo pipefail
cd "$(dirname "$0")"
sortie=node_modules/.cache/tests-node
rm -rf "$sortie"
mkdir -p "$sortie"
mapfile -t specs < <(find src -name '*.spec.ts' | sort)
for s in "${specs[@]}"; do
  nom=$(echo "$s" | sed 's#^src/##; s#/#__#g; s#\.ts$#.mjs#')
  npx --no-install esbuild "$s" --bundle --platform=node --format=esm --packages=external \
    --log-level=warning --outfile="$sortie/$nom"
done
node --test "$sortie"/*.mjs
