# Maintainer-controlled RPM publication

V1.6 is not published by this implementation. Local RPMs, Actions workflow artifacts, draft releases, and public Releases are distinct. Ordinary users can download without cloning **only after a maintainer publishes the checked RPM assets on GitHub Releases**.

## Review and preparation

1. Review the complete diff, run CI and the [release checklist](V1_4_RELEASE_CHECKLIST.md), and test the candidate RPM in disposable Fedora storage. Current support claims are limited to Fedora 45.
2. Configure branch protection/review rules on `main`. Create a GitHub Actions environment named `release` restricted to `main`, with required reviewers where available. The YAML references this environment but cannot create its protection rules. See [GitHub environment documentation](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).
3. Merge the reviewed commit to `main` only after approval. The source version, RPM spec and AppStream must agree. No script here commits, pushes or tags for you.
4. Intentionally create and push the version tag for that exact reviewed commit. Once V1.6 verification/approval is complete:

```bash
git switch main
git pull --ff-only
RELEASE_COMMIT=$(git rev-parse HEAD)
git tag -a v1.6.1 "$RELEASE_COMMIT" -m 'TidyLinux 1.6.1 release candidate'
git push origin v1.6.1
```

Do not run these commands until the maintainer approves that commit. Do not reuse/move an already published tag.

## Explicit draft workflow

From GitHub Actions, select **Prepare reviewed release draft**, choose branch `main`, and enter `target_tag=v1.6.1` plus the full reviewed 40-character `target_commit`. Alternatively, with authenticated GitHub CLI:

```bash
gh workflow run release.yml --ref main -f target_tag=v1.6.1 -f target_commit="$RELEASE_COMMIT"
```

The manual workflow verifies that HEAD, the existing tag and the entered commit match, that the commit is on `main`, and that the package version matches the tag. A read-only Fedora 45 build job runs tests, native GUI smoke, desktop/AppStream checks, builds/validates RPMs, and prepares checked assets. Build artifacts are also available from that workflow run. It does not create tags.

After the configured environment approval, a separate job with repository write permission creates **a draft prerelease only**, with the RPM, `SHA256SUMS`, `RELEASE_NOTES.md`, and `SUPPORTED_FEDORA.md`. Existing releases are refused, not overwritten. Any build/check failure prevents the draft job; failed asset upload may leave an incomplete draft for manual review. No ordinary push/PR publishes anything. See the [GitHub CLI release documentation](https://cli.github.com/manual/gh_release_create).

## Final human approval

Review the draft commit, notes, actual filenames, supported Fedora version and checksums. Download the assets and run `sha256sum -c SHA256SUMS`. Confirm the installed RPM works in a disposable environment. Decide signing and stable/prerelease status. Checksums are not independent authenticity signatures; current RPMs are unsigned.

Only after final approval, click **Publish release** in GitHub. For an approved public prerelease, the equivalent explicit command is:

```bash
gh release edit v1.6.1 --draft=false --prerelease
```

A stable release requires a separate maintainer decision to remove prerelease status. No public upload/publication has been performed by this development task. Hosted workflow execution and configured approval rules must be verified on GitHub before relying on this process.

## Local assets

Use a clean release workspace so exactly one candidate RPM exists:

```bash
bash scripts/build_rpm.sh
python3 scripts/prepare_release.py --tag v1.6.1
# If multiple local builds exist, pass --rpm /absolute/path/to/the/reviewed.rpm
cd dist/release
sha256sum -c SHA256SUMS
```

These commands only build/prepare local files. The preparer refuses mismatched versions, unexpected Fedora metadata, multiple candidates or an existing destination. It does not overwrite an earlier release directory or call GitHub.
