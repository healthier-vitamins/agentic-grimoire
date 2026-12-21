# Sign-in catalog

`scout setup signin` lists the sites below, asks which ones you want, and opens each site's
login page in Neko. You sign in yourself, in the Neko viewer. Scout never types passwords
and never reads cookies or the browser's password store. It records only which sites it
opened for you and when, in `~/.config/scout/signins.toml`.

- `catalog.toml` (this folder) ships with scout. Add sites here that anyone could use.
- `~/.config/scout/signin.local.toml` is yours alone: a school portal, a work tenant. Scout
  reads it after the catalog and never ships it. Create it when you need it.

## Add a site

Add one `[[site]]` block, to either file:

```toml
[[site]]
name = "Example"                              # what the list shows
why = "What signing in unlocks, in one line."  # why someone would want it
login = "https://example.com/login"           # the page scout opens for you
check = "https://example.com/account"         # a page only a signed-in user can see
signed_out = "Log in"                         # text that page shows when you are signed out
```

- `login`: the site's own sign-in page. For a site that signs in through Google or
  Microsoft, still use the site's page; it hands you to the right provider.
- `check` and `signed_out`: a quick way for an agent to tell whether you are still signed in,
  by opening `check` in Neko and looking for `signed_out` in the page text. Pick a settings or
  profile page, since those always redirect to the login page when you are signed out.
- Keep one block per site. Run `scout setup signin` again to open the new one.

## Safety

The rule scout loads (`rules/web-access.md`) holds for every signed-in site: agents submit
no forms, purchases, messages or posts without your go-ahead for that action, and never
open the password manager. A login or 2FA prompt always goes to you.
