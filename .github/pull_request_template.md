<!-- One extension per pull request. -->

**What it does:**

**Source code:** <!-- where the archive's code can be read -->

Automatic checks cover the entry, the download and its sha256, the size (50 MB at most), the manifest, the `api` and the id. Their summary (the `check` job) shows every file, or what changed since the listed version.

Then the owner accepts, after reading it:

- [ ] It does what it says, and matches the source code.
- [ ] It reaches no further than it needs: it runs with the user's files and accounts.
- [ ] No obfuscated code, no binary without source.
- [ ] The license lets anyone install it.
