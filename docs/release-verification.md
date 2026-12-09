# Verify a release

Releases are produced only by the tag workflow in
`.github/workflows/release.yml` on a public repository. The workflow builds with
`--require-clean`, verifies the release, runs SCA gates, and attests the release
artifacts with GitHub OIDC and Sigstore. No private signing key is stored in the
repository.

Approval, residual-risk acceptance, retention and the final review gate are
defined in [release governance](release-governance.md). Release operations must
configure a protected `release` environment with the
required reviewers, a tag ruleset that prevents moving or deleting `v*` tags,
and immutable releases where available. The workflow does not verify those
repository settings; operators must confirm them before tagging.

Download the `dist` assets into `release-dist/` and the evidence assets into
`release-evidence/`. Set `COMMIT_SHA` to the commit peeled from the tag, then
verify each artifact's provenance before trusting it:

```bash
COMMIT_SHA=<commit-sha>
gh attestation verify release-dist/BBB-Presentation-Downloader.pyz \
  --repo rfernandezfranco/bbb-presentation-downloader \
  --signer-workflow rfernandezfranco/bbb-presentation-downloader/.github/workflows/release.yml \
  --source-ref refs/tags/vX.Y.Z --source-digest "$COMMIT_SHA"

gh attestation verify release-dist/BBB-Presentation-Downloader.zip \
  --repo rfernandezfranco/bbb-presentation-downloader \
  --signer-workflow rfernandezfranco/bbb-presentation-downloader/.github/workflows/release.yml \
  --source-ref refs/tags/vX.Y.Z --source-digest "$COMMIT_SHA"

for asset in release-dist/* release-evidence/*; do
  gh attestation verify "$asset" --repo rfernandezfranco/bbb-presentation-downloader \
    --signer-workflow rfernandezfranco/bbb-presentation-downloader/.github/workflows/release.yml \
    --source-ref refs/tags/vX.Y.Z --source-digest "$COMMIT_SHA"
done
```

Verify the attestation first. Only after it passes should you check the local
checksums and release consistency:

```bash
# Keep the five release files (four payloads plus SHA256SUMS) in a separate directory.
(cd release-dist && sha256sum -c SHA256SUMS)
python3 /path/to/repo/tools/package_app.py --verify release-dist
```

The `SHA256SUMS` file covers the four payload files: application, launcher ZIP,
SBOM and build record. `SHA256SUMS` itself is not listed inside that file. SCA reports and dependency evidence are separate attested release
assets. Do not use hashes or identities supplied only inside an artifact as the
trust root; the expected repository, workflow path and tag are the external
identity inputs.

For offline verification, retain the GitHub/Sigstore trust root and attestation
bundle according to GitHub's documentation. A local checksum without a valid
attestation detects accidental corruption, not a coordinated replacement.
