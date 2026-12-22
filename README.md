# Flatpak for Antigravity

Unofficial Flatpak packaging for Google's [Antigravity](https://antigravity.google)
app — the agentic desktop application ("Antigravity 2", the
[Antigravity App](https://antigravity.google/product/antigravity-2)), not the
standalone Antigravity IDE.

The Flatpak uses Google's official Linux AppImage builds for **x86_64 and
aarch64**. The app is Electron, so the package follows the Claude and ChatGPT
Flatpaks: the freedesktop SDK as runtime, the Electron BaseApp with Zypak for
Chromium's sandbox, and the AppImage as `extra-data`.

## Building and installing

```sh
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

With a host `flatpak-builder`:

```sh
flatpak-builder --force-clean --user --install-deps-from=flathub --repo=repo --install builddir com.google.Antigravity/com.google.Antigravity.yaml
```

With `org.flatpak.Builder`, build only, and install with the host's
`flatpak`. Installing runs `apply_extra` in a bubblewrap sandbox, which cannot
be created from inside the Builder's own sandbox. `FLATPAK_USER_DIR` points
the Builder at your real user installation rather than its private one:

```sh
flatpak run --env=FLATPAK_USER_DIR="$HOME/.local/share/flatpak" --command=flatpak-builder org.flatpak.Builder --force-clean --user --install-deps-from=flathub --repo=repo builddir com.google.Antigravity/com.google.Antigravity.yaml
```

```sh
flatpak remote-add --user --no-gpg-verify --if-not-exists antigravity-local "$PWD/repo"
```

```sh
flatpak install --user antigravity-local com.google.Antigravity
```

```sh
flatpak run com.google.Antigravity
```

The source repository and the published Flatpak remote contain no Google
application code. Installing from either, Flatpak downloads the architecture's
AppImage straight from Google, verifies its pinned SHA-256 and size, and runs
`apply_extra` locally.

The `.flatpak` bundles attached to releases are the exception. Flatpak never
downloads extra-data while installing a bundle, so a working bundle has to
carry the AppImage inside it, and these do.

An AppImage is a small ELF runtime with a squashfs image appended.
`apply_extra` never executes it: it reads where the ELF ends from the header,
has `unsquashfs` — built into the Flatpak from squashfs-tools — unpack the
image from that offset into `/app/extra/antigravity`, checks that the binaries
match the AppImage's architecture, and removes:

- `chrome-sandbox`, because Zypak provides the sandbox and Chromium aborts on a
  non-setuid helper;
- `AppRun`, the AppImage's own desktop entry and icon, and the `usr/lib`
  libraries `AppRun` puts on the library path — the launcher execs the binary
  directly, and the runtime provides the libraries;
- `resources/package-type`, should one ever appear. Without it the bundled
  electron-updater is the AppImage updater, which only acts when `$APPIMAGE`
  is set; the launcher unsets it. Updates come through Flatpak.

## Upstream verification

Google publishes the Linux builds without a signature that can be checked
here. The download page offers `tar.gz` archives with no published hash; the
AppImages come from the app's own electron-updater feed — the URL in its
`resources/app-update.yml` — which lists, per architecture, the current
version's AppImage with its `sha512` and size:

- `…/manifest/latest-x64-linux.yml`
- `…/manifest/latest-arm64-linux-arm64.yml`

That feed, fetched over TLS from Google's Cloud Run endpoint, is the trust
anchor: the same one the app itself relies on to update. `update-feed-metadata.py`

1. reads both feeds and refuses if they disagree on the version, or if it
   differs from the version the manifest asks for;
2. downloads each AppImage and requires the feed's `sha512` and size exactly;
3. writes the feed's URL (the release path carries a build id Renovate cannot
   know), the SHA-256 Flatpak needs and the size into the manifest.

Flatpak checks the SHA-256 and size again on every install. CI's `verify-pins`
job runs `update-feed-metadata.py --check` on every build, which compares the
pins with the live feed without downloading anything, and the build's smoke
test fails if the installed payload's `app-update.yml` ever names a different
feed.

Up to 2.41 the feed also listed a `.deb`, and that was the payload. Since
2.42.0 it lists only the AppImage. The `.deb` is still published beside it, and
now configures an apt repository
(`us-central1-apt.pkg.dev/projects/antigravity-auto-updater-dev`,
`antigravity-app-debian`), but that repository is empty and nothing else
publishes the `.deb`'s hash. If Google starts filling it, a signed apt index
would be a stronger anchor than the feed.

## Sandboxing

The app has no access to the real home directory. `--persist=.gemini` gives it
a private `~/.gemini` — Antigravity's config, MCP servers, plugins, skills and
workflows — stored on the host at `~/.var/app/com.google.Antigravity/.gemini`.
It is not shared with a host-installed Gemini CLI or Antigravity. Files reach
the app through the file chooser portal; to let it work on existing checkouts,
grant the directory that holds them:

```sh
flatpak override --user --filesystem=~/src com.google.Antigravity
```

The agent's language server can confine commands with Landlock. Whether
Flatpak's seccomp filter lets it do so inside the sandbox is not verified yet.

### Login keyring

The app is not granted `--talk-name=org.freedesktop.secrets`. Secret Service
has no per-application isolation: a client allowed onto it can read other
unlocked secrets too, and here that would extend to every command the agent
runs. To opt into the login keyring:

```sh
flatpak override --user --talk-name=org.freedesktop.secrets com.google.Antigravity
```

Undo it with `--no-talk-name=org.freedesktop.secrets`. Expect to sign in again
after switching.

## Adding tools

VS Code tool extensions such as `podman` are detected automatically under
`/app/tools` — note the branch, which has to match the manifest (`fish` and
`git-lfs` are not published for it yet):

```sh
flatpak install flathub com.visualstudio.code.tool.podman//26.08
```

SDK extensions are opt-in through `FLATPAK_ENABLE_SDK_EXT`, as a
comma-separated list of short names or `*` for everything installed:

```sh
flatpak install flathub org.freedesktop.Sdk.Extension.golang//26.08
flatpak run --env=FLATPAK_ENABLE_SDK_EXT=golang com.google.Antigravity
```

The launcher records what it wired up:

```sh
tail ~/.var/app/com.google.Antigravity/cache/antigravity-flatpak/launcher.log
```

## Updating Antigravity

Renovate reads the x64 feed through a custom datasource and bumps the version
in both URLs in one automerged `antigravity` group. The post-Renovate workflow
then resolves the build id, SHA-256 and size from the feed and adds the
metainfo release:

```sh
./com.google.Antigravity/update-feed-metadata.py
./com.google.Antigravity/update-metainfo.sh
```

The updater needs `curl` and a `python3` with PyYAML. `--print-version` prints
`antigravity=<version>` without touching the network.

The feed only publishes the newest release. The updater therefore pins
whatever the feed serves at that moment, and only if it is the version the
manifest asks for.

## CI

`.github/workflows/flatpak-build.yaml` builds natively on `ubuntu-24.04` and
`ubuntu-24.04-arm`, installs each result — which runs `apply_extra` against
that architecture's AppImage — and checks the payload and its library
dependencies inside the sandbox. A `publish` job merges both architectures into
one signed OSTree repository for GitHub Pages, and release bundles are attached
per architecture.

The build runs in the `flatpak-github-actions:freedesktop-26.08` container and
uses the freedesktop SDK and Platform that image ships, not Flathub's newest:
the job masks them before `flatpak-builder`. Updating them fails on
AWS-hosted runners with "Invalid cross-device link", because Ubuntu's
`linux-aws` kernel has overlayfs `redirect_dir` disabled, and the old
deployment lives in a lower layer of the image. A newer SDK reaches CI only
when the image is rebuilt. Installed apps are unaffected: they use whichever
`org.freedesktop.Sdk//26.08` the user has from Flathub.

It expects:

- variables `GPG_KEY_ID`, `GPG_KEY_GREP`, and `APP_CLIENT_ID`
- secrets `GPG_PRIVATE_KEY`, `GPG_PASSPHRASE`, and `APP_PRIVATE_KEY`
- GitHub Pages enabled with GitHub Actions as its source
- the GitHub App installed on the repository with Contents read and write
- arm64 hosted runners, which are free for public repositories

Once published:

```sh
flatpak remote-add --if-not-exists --user antigravity-flatpak https://kk-daniel.github.io/antigravity-flatpak/antigravity.flatpakrepo
```

```sh
flatpak install --user antigravity-flatpak com.google.Antigravity
```

## Licence

MIT for the packaging in this repository. Antigravity itself is proprietary,
© Google LLC, and covered by [Antigravity's terms](https://antigravity.google/terms).
It is downloaded directly from Google at Flatpak installation time and is not
redistributed by this source repository or its Flatpak remote; the release
bundles do embed it, as described above.
