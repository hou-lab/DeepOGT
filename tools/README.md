# Release tooling

- `build_release.py` builds the v1.0.0 source/resource archive from an explicit
  allowlist and verifies the runtime manifests.
- `sign_release.sh` checks the archive SHA-256, signs the checksum file using
  the full fingerprint in `RELEASE_KEY_ID`, and verifies the signature using
  `RELEASE_KEY.asc`. It places the signature, public key and fingerprint beside
  the checksum file.

Run `python3 tools/build_release.py --check` before every release and
`python3 tools/build_release.py` to create `dist/deepogt-v1.0.0.tar.gz`.

Run `bash tools/sign_release.sh` after the build. To sign a staged release, pass
the path to its `.tar.gz.sha256` file. The signer uses
`$XDG_DATA_HOME/deepogt/release-signing` (or
`$HOME/.local/share/deepogt/release-signing`) if the directory exists. Set
`DEEPOGT_SIGNING_HOME` for a different directory with the same layout. Its
`gnupg/` holds the keyring and its `passphrase` file supplies the signing
passphrase. Restrict the directory to the signing account and keep it outside
the project. Without a dedicated signing directory, the signer uses the
configured GPG keyring.
