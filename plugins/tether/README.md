# tether

Search the web and read public pages through your own computer from your other devices and apps. A small MCP server
(the **hub**) signs you in and asks **nexus** to run the search. Nexus is the name tether gives
your home computer: the one whose signed-in browser, Claude and Codex do the searching, through
[Scout](../scout).

    your devices and apps ──▶ hub (signs you in) ──▶ nexus (searches)

## What you need

- Linux with systemd. Nothing else is supported yet.
- [uv](https://docs.astral.sh/uv/) on every computer tether runs on.
- On nexus, the Scout plugin, set up (`scout setup`).
- Then one of the three setups below.

| Setup | Searches run on | Hub (the front door) runs on | Who can reach it | Also needs |
|---|---|---|---|---|
| `tailscale` | your computer | the same one | your own devices on your tailnet | [Tailscale](https://tailscale.com/download) |
| `cloudflare` | your computer | the same one | any device and claude.ai, after your sign-in | cloudflared, a domain on Cloudflare |
| `split-home` then `split-server` | home computer | server | the same as `cloudflare` | Tailscale on both; cloudflared and the domain on the server |

## Set it up

Install the plugin, then run `/tether-setup` in Claude Code, or in a terminal:

```sh
claude plugin marketplace add healthier-vitamins/agentic-grimoire
claude plugin install tether@agentic-grimoire

# the newest installed version: an update leaves the old folders beside it
tether=$(ls -t ~/.claude/plugins/cache/agentic-grimoire/tether/*/bin/tether | head -1)
"$tether" setup --plan   # preview, changes nothing
"$tether" setup          # do it; safe to rerun
```

In Codex, add the plugin and take the same command from Codex's plugin folder:

```sh
codex plugin marketplace add healthier-vitamins/agentic-grimoire
codex plugin add tether@agentic-grimoire
tether=$(ls -t ~/.codex/plugins/cache/agentic-grimoire/tether/*/bin/tether | head -1)
```

Tether offers two tools: `web_search`, and `read_page`, which returns the text of one public page
through Scout's web gate, cut at 20,000 characters. Neko reads it, in a private window without
your signed-in accounts, scrolled to the end at a person's pace, so a long page can take over a
minute. Crawl4AI reads what Neko cannot open. It refuses addresses in your home
network and on your tailnet. A setup made before `read_page` offers only search until you add it
to `offers` in `devices.toml`: `offers = ["web_search", "read_page"]`.

A search repeated within 10 minutes returns the same results without searching again, unless one of
the searches failed or was not signed in.

A menu asks which setup you want (arrows and Enter; `q` leaves). Every answer is also a flag:
`--mode`, `--email`, `--hostname`, `--server`, `--pairing`. A `you:` line is a step only you can
do. At the end setup prints the line that adds tether to Claude Code, except on the home computer
of two, which prints the line for the server.

After the first run the `tether` command is installed for good (`uv tool install`), and the
services run it. After a plugin update, run the lines above again to upgrade: a bare
`tether setup` runs the installed copy and upgrades nothing. The install takes the newest
versions of the libraries tether needs that day, not the ones in `uv.lock`.

After a Scout update on nexus, run `tether setup` there: nexus reads Scout's search code when it
starts, so setup restarts it.

### Two computers

Set up the home computer first. It makes a shared secret and prints one line that starts with
`tether-pair:`. Run setup on the server and paste that line at the hidden prompt. The line is a
secret: it lets the server ask your home computer to search. `--pairing` also takes it, but a
flag shows in the process list and your shell history.

To replace a line that leaked, delete `~/.config/tether/nexus.env` on the home computer and run
setup there. Then delete `~/.config/tether/hub.env` on the server, run `tether setup` and paste
the new line.

### The Cloudflare API token

Setup makes the tunnel, the DNS name and the Access application itself. It needs a token once,
typed hidden or read from `CLOUDFLARE_API_TOKEN`, and never saves it. The hidden prompt is the
safer way: a variable is also seen by what starts setup, such as `uvx` and the build it runs.
Create it under My Profile > API Tokens with:

- Account: Cloudflare Tunnel: Edit
- Account: Access: Apps and Policies: Edit
- Account: Access: Organizations, Identity Providers, and Groups: Read
- Zone: DNS: Edit, and Zone: Zone: Read, for your domain

Open Zero Trust once in the dashboard first, so your account has a team name. Setup stops
rather than take over a DNS name, tunnel, Access application or Access policy it did not make.
If you later change to `tailscale` or to another hostname, setup prints what is left at
Cloudflare for you to delete.

Use a hostname one level under your domain (`hub.example.com`): a deeper one
(`hub.home.example.com`) needs a Cloudflare Advanced Certificate.

A rerun goes back to Cloudflare only when the hostname, email or port changed, or when
`CLOUDFLARE_API_TOKEN` is set. It puts right what tether needs to work and stay closed (managed
OAuth, Claude's callback addresses, its Access policy, its tunnel rule for `/mcp`, the 404 rule at the end,
its DNS record) and keeps your other edits, such as the session length, login methods, extra
callback addresses, extra tunnel rules and Block policies. Two kinds of edit are undone, because
they let someone else in:

- Any other policy on tether's Access application that lets someone in (Allow, Bypass, Service
  Auth) is taken off it. A reusable policy stays in your account; one made only for this
  application may be deleted.
- Tether's own policy includes your email and nothing else, so an old email loses access. Its
  Require and Exclude rules stay.

In claude.ai, add the URL under Customize > Connectors > Add > Custom > Web, then sign in.

## How sign-in works

**Cloudflare.** Cloudflare Access sends each request through only after you sign in with the
email you gave, and the hub checks the token Access signs. The hub and nexus listen on
127.0.0.1 (nexus on its Tailscale address in the two-computer setup).

**Tailscale.** `tailscale serve` sits in front of the hub, which listens on 127.0.0.1 only, and
tells it which Tailscale user is calling. The hub admits only your login, and only for this
computer's own tailnet name.

- A **tagged** device has no user, so it is refused. Use a device signed in as you.
- The address is plain `http` on purpose: Tailscale already encrypts the traffic, and an
  `https` certificate would publish your computer's name in public certificate logs.
- A program already running on the hub's computer can send the same headers Tailscale does and
  get in. Use this setup on a computer only you use.
- Never turn on Tailscale Funnel for this port: it is for the public internet, and this sign-in
  is for your tailnet. Setup refuses a funnelled port.

## Check it

`tether doctor` checks every link, from the programs to the front door, and names the fix for
each one that fails. It leaves out a link that needs a failed one, so each fault shows at its
cause. `tether setup --plan` shows what setup would change.

## Turn it off

`tether off` closes the way in and stops the services on this computer, and keeps your settings.
`tether setup` turns it back on with the same address and sign-in, and asks for no Cloudflare
token. In the Cloudflare setups the tunnel, DNS record and Access application stay in your
account and lead nowhere meanwhile. With two computers, run it on the server to close the
public address, and on the home computer too to stop searches there.

## Where things are

| Path | What it holds |
|---|---|
| `~/.config/tether/` | `nexus.env`, `hub.env`, `devices.toml`, `cloudflared.token` (all mode 600), `setup.json`, the call log in `data/` |
| `~/.config/systemd/user/tether-*.service` | `nexus`, `hub`, and `cloudflared` services |

The call log keeps every search and page read and who made it, cancelled ones too, and nothing ever deletes
it. Delete `data/calls.jsonl` yourself when you want it gone.

Ports: hub 127.0.0.1:8098, nexus 8765, `tailscale serve` 8099. If one is taken, setup says
which variable moves it.

To remove tether, on each computer:

1. Run `tether off`. If it says Tailscale's port may still be open, follow that line first.
2. Run `uv tool uninstall tether` and delete `~/.config/tether`.
3. In a Cloudflare setup only, delete the tunnel, DNS record, Access application and Access
   policy in the dashboard.

## By hand: the hub in Docker, and devices with service tokens

This is for running the hub yourself instead of through `setup`.

`Dockerfile` and `compose.yaml` run the hub. Put two files beside them that are not in git:

- `hub.env`: `TETHER_TEAM_DOMAIN`, `TETHER_OWNER_EMAIL`, `TETHER_MCP_AUD`, `TETHER_AGENT_AUD`,
  `TETHER_NEXUS_URL`, `TETHER_NEXUS_SECRET`.
- `devices.toml`: one table per device (see `src/tether/devices.py`).

Then `docker compose up -d --build`. The call log (`calls.jsonl`) lives on the `tether_data`
volume. `tether nexus` reads these environment variables (setup's service loads them from
`~/.config/tether/nexus.env`): `TETHER_NEXUS_BIND` (the Tailscale address), `TETHER_NEXUS_PORT`,
`TETHER_HUB_ADDRESS`, `TETHER_NEXUS_SECRET` and `TETHER_CAPABILITIES` (`web_search read_page`). Restart
nexus before deploying a newer hub: the hub gives up on a nexus that sends nothing for 20 s.

The tunnel in front of a hand-run hub needs one rule for each path you use, then
`http_status:404` last: your hostname with path `^/mcp(/|$)`, and for devices your hostname with
path `^/agent(/|$)`, both to the hub. Setup writes only the `/mcp` rule.

A device without a browser sign-in uses `https://hub.example.com/agent/mcp` with a Cloudflare
service token in the `CF-Access-Client-Id` and `CF-Access-Client-Secret` headers:

1. In Cloudflare, create a service token and add it to the `/agent` Access application's policy.
2. Add a table to `devices.toml` with the token's client id, the tools it `offers` and the
   tools it `may_call` (`"nexus.web_search"`, `"nexus.read_page"`). The hub reads the file on every request.

To revoke it, delete its table (its next call gets 401) and delete the token in Cloudflare.

## Run the checks

    uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run pyright

`TETHER_LIVE=1 uv run pytest tests/test_live_tailscale.py` also sets up a real Tailscale
install under a test name on this computer, runs real searches, and removes it again.
