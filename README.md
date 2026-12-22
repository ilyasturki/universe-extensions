# universe-extensions

Modules, sources and themes for [Universe](https://github.com/ilyasturki/universe). They aren't sandboxed: each runs as you.

## Share yours

1. [Write it](https://github.com/ilyasturki/universe/blob/main/docs/extensions.md).
2. Pack its folder as a tar or zip, 50 MB at most, and attach it to a release. GitHub's "Source code" archives don't work: their bytes can change.
3. Open a pull request adding `extensions/<id>.toml`:

```toml
id = "now-playing"
kind = "module"   # or source, theme
name = "Now Playing"
description = "Shows the game you play as your chat status."
url = "https://github.com/jane/now-playing/releases/download/v1.2.0/now-playing.tar.gz"
sha256 = "…"      # sha256sum now-playing.tar.gz
# optional
author = "Jane Doe"
license = "MIT"
homepage = "https://github.com/jane/now-playing"
screenshot = "https://example.org/shot.png"
```

Every text is one plain line: no markup, no line break. `name` is the one in your manifest, and no link in the archive leads outside it.

Automatic checks run first, and point out a name that looks like another's. Then the owner reads your files and accepts. To update, change `url` and `sha256`.

A broken entry leaves the index until fixed. To take one down, delete it and add it to `removed.toml`.

Tests: `python3 -m unittest discover -s tests`
