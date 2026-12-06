#!/usr/bin/env bash
# Sign the release checksum file with the project release key.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ASSET="${1:-$ROOT/dist/deepogt-v1.0.0.tar.gz.sha256}"
KEY=$(<"$ROOT/RELEASE_KEY_ID")
[[ "$KEY" =~ ^[A-F0-9]{40}$ ]] || { echo "error: invalid release fingerprint" >&2; exit 1; }
[ -f "$ASSET" ] || { echo "error: checksum file not found: $ASSET" >&2; exit 1; }

OUTPUT_DIR="$(cd "$(dirname "$ASSET")" && pwd)"
CHECKSUM="$(basename "$ASSET")"
(cd "$OUTPUT_DIR" && sha256sum --check --strict "$CHECKSUM")

SIGNING_HOME="${DEEPOGT_SIGNING_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/deepogt/release-signing}"
GPG=(gpg --batch)
if [[ -n "${DEEPOGT_SIGNING_HOME:-}" || -d "$SIGNING_HOME" ]]; then
  GPG+=(--homedir "$SIGNING_HOME/gnupg" --pinentry-mode loopback
        --passphrase-file "$SIGNING_HOME/passphrase")
fi

STAGING="$(mktemp -d "$OUTPUT_DIR/.deepogt-sign.XXXXXX")"
trap 'rm -rf -- "$STAGING"' EXIT
"${GPG[@]}" --armor --detach-sign --local-user "${KEY}!" \
  --output "$STAGING/$CHECKSUM.asc" "$OUTPUT_DIR/$CHECKSUM"
gpg --batch --homedir "$STAGING" --dearmor --output "$STAGING/release.gpg" "$ROOT/RELEASE_KEY.asc"
gpgv --homedir "$STAGING" --keyring "$STAGING/release.gpg" \
  "$STAGING/$CHECKSUM.asc" "$OUTPUT_DIR/$CHECKSUM"

install -m 644 "$ROOT/RELEASE_KEY.asc" "$STAGING/RELEASE_KEY.asc"
install -m 644 "$ROOT/RELEASE_KEY_ID" "$STAGING/RELEASE_KEY_ID"
mv -- "$STAGING/RELEASE_KEY.asc" "$STAGING/RELEASE_KEY_ID" "$OUTPUT_DIR/"
mv -- "$STAGING/$CHECKSUM.asc" "$OUTPUT_DIR/$CHECKSUM.asc"
printf 'signed %s\nfingerprint %s\n' "$OUTPUT_DIR/$CHECKSUM" "$KEY"
