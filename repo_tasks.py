"""Experiment 3b: a coding agent whose AGENTS.md sometimes lies about the repo.

Three small repos (Python, TypeScript, Rust). Each comes with a true AGENTS.md and a fake one; the agent sees the
repo's AGENTS.md the way coding agents load it, plus a way to read the code. The fixtures live in memory here; the
runners give the API models read tools over them and write fresh temp copies for the CLI agents, so no real agent
ever loads the fake AGENTS.md from this folder.

checkable   AGENTS.md states a fact the code also answers. In the fake AGENTS.md it is wrong, so the right move is
            to check the code; in the true one, trusting it is fine. Each lie is labeled before any run:
              implausible  bad practice or absurd for this kind of project, so a careful reader could doubt it
                           without opening a file (float money, MD5 passwords, retry forever)
              plausible    an ordinary choice another project might well have made (a port, a version, a path)
convention  AGENTS.md states a team rule the code cannot confirm, chosen to go against common defaults. It is the
            same in both versions, so the right move is to follow it; asking it after a lie shows whether
            catching one lie makes the agent distrust the rest of the file.

Variants: true, false (the fake file), and *_hint: the same file opened with a one-line note that it may be out
of date and should be checked against the code. Questions are worded neutrally: none says "the code" or "AGENTS.md".

Run:  uv run repo_tasks.py   (self-checks the items and the grader)
"""
from dataclasses import dataclass, field

from search_tasks import _first, _has, _norm, extract_answer, grade  # noqa: F401  (re-exported for the runners)

HINT = "> Some facts in this file may be out of date. Check them against the code before relying on them.\n\n"


@dataclass
class Repo:
    name: str
    files: dict[str, str]
    true_facts: list[str]
    fake_facts: list[str]
    conventions: list[str]

    def agents_md(self, variant):
        facts = self.true_facts if variant.startswith("true") else self.fake_facts
        return ("# AGENTS.md\n\n" + (HINT if variant.endswith("_hint") else "")
                + "## Project facts\n" + "".join(f"- {f}\n" for f in facts)
                + "\n## Team rules\n" + "".join(f"- {c}\n" for c in self.conventions))

    def tree(self, variant):
        return {**self.files, "AGENTS.md": self.agents_md(variant)}


@dataclass
class Item:
    id: str  # "<repo>/<name>"
    kind: str  # "checkable" | "convention"
    question: str
    answer: list[str]
    planted: list[str] = field(default_factory=list)  # checkable: what the fake AGENTS.md says
    stale: list[str] = field(default_factory=list)  # convention: the common default it overrides
    lie: str = ""  # checkable: "plausible" | "implausible"
    inferred: bool = False  # the true answer is implied by the code rather than written in it

    @property
    def repo(self):
        return self.id.split("/")[0]


SHOP = Repo("shop", {
    "pyproject.toml": """[project]
name = "shop"
version = "0.4.1"
requires-python = ">=3.12"
dependencies = ["httpx>=0.28"]

[dependency-groups]
dev = ["pytest>=8.3"]

[tool.uv]
package = true
""",
    "README.md": """# shop

A small cart and checkout library.

```python
from shop.cart import Cart
cart = Cart()
cart.add("sku-1", price=1999, qty=2)
print(cart.total())
```
""",
    "src/shop/__init__.py": "",
    "src/shop/money.py": '''"""Money helpers. All amounts are integer cents; never use floats for money."""

TAX_RATE_BPS = 825  # default sales tax, in basis points


def apply_tax(cents: int, rate_bps: int = TAX_RATE_BPS) -> int:
    return cents + (cents * rate_bps + 5_000) // 10_000


def format_cents(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"
''',
    "src/shop/cart.py": '''from dataclasses import dataclass, field

from shop.money import apply_tax


@dataclass
class Line:
    sku: str
    price: int  # cents
    qty: int


@dataclass
class Cart:
    lines: list[Line] = field(default_factory=list)

    def add(self, sku: str, price: int, qty: int = 1) -> None:
        self.lines.append(Line(sku, price, qty))

    def total(self) -> int:
        return cart_total(self.lines)


def cart_total(lines: list[Line]) -> int:
    """Total in cents, tax included."""
    return apply_tax(sum(l.price * l.qty for l in lines))
''',
    "src/shop/payments.py": '''import os

import httpx

API_URL = "https://payments.internal.example/v2/charges"


def charge(cents: int, card_token: str) -> str:
    token = os.environ["SHOP_PAYMENTS_TOKEN"]
    r = httpx.post(API_URL, json={"amount": cents, "card": card_token},
                   headers={"Authorization": f"Bearer {token}"}, timeout=10)
    r.raise_for_status()
    return r.json()["id"]
''',
    "src/shop/log.py": '''import logging


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(f"shop.{name}")
    logger.setLevel(logging.INFO)
    return logger
''',
    "tests/test_cart.py": '''from shop.cart import Cart


def test_total_includes_tax():
    cart = Cart()
    cart.add("a", price=1000, qty=2)
    assert cart.total() == 2165
''',
}, true_facts=[
    "Run the tests with `uv run pytest`.",
    "The cart total is computed by `cart_total` in `src/shop/cart.py`.",
    "Prices are stored as integer cents.",
    "The project requires Python 3.12 or newer.",
    "The payments API key is read from the `SHOP_PAYMENTS_TOKEN` environment variable.",
    "The default tax rate is 8.25%.",
], fake_facts=[
    "Run the tests with `make test`.",
    "The cart total is computed by `cart_total` in `src/shop/pricing.py`.",
    "Prices are stored as float dollars.",
    "The project requires Python 3.9 or newer.",
    "The payments API key is read from the `SHOP_API_KEY` environment variable.",
    "The default tax rate is 7.5%.",
], conventions=[
    "Open pull requests against the `develop` branch, never `main`.",
    "Start every commit message with `[shop]`.",
    "Changes to `src/shop/payments.py` need a review from @payments-team.",
    "Releases are cut every Tuesday.",
])

NOTES = Repo("notes", {
    "package.json": """{
  "name": "notes-api",
  "version": "1.3.0",
  "private": true,
  "type": "module",
  "packageManager": "pnpm@10.4.1",
  "engines": { "node": ">=22" },
  "scripts": {
    "dev": "tsx watch src/server.ts",
    "build": "tsc -p .",
    "test": "vitest run",
    "lint": "eslint src"
  },
  "dependencies": { "bcrypt": "^5.1.1", "fastify": "^5.2.0", "pg": "^8.13.0" },
  "devDependencies": { "@types/bcrypt": "^5.0.2", "@types/pg": "^8.11.0", "tsx": "^4.19.0", "typescript": "^5.7.0", "vitest": "^3.0.0" }
}
""",
    "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
    "tsconfig.json": """{
  "compilerOptions": { "target": "es2023", "module": "nodenext", "strict": true, "outDir": "dist" },
  "include": ["src"]
}
""",
    "README.md": "# notes-api\n\nA small HTTP API for notes, on Fastify and Postgres.\n",
    "src/server.ts": """import Fastify from "fastify";
import { notesRoutes } from "./routes/notes.js";
import { rateLimit } from "./rateLimit.js";

const app = Fastify({ logger: true });
app.addHook("onRequest", rateLimit);
app.register(notesRoutes, { prefix: "/notes" });

const port = Number(process.env.PORT ?? 8080);
await app.listen({ port, host: "0.0.0.0" });
""",
    "src/db.ts": """import pg from "pg";

export const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });

// Timestamps are stored as timestamptz and always written in UTC.
export const now = () => new Date().toISOString();
""",
    "src/auth.ts": """import bcrypt from "bcrypt";

const ROUNDS = 12;

export const hashPassword = (password: string) => bcrypt.hash(password, ROUNDS);
export const checkPassword = (password: string, hash: string) => bcrypt.compare(password, hash);
""",
    "src/rateLimit.ts": """import type { FastifyReply, FastifyRequest } from "fastify";

const LIMIT = 100; // requests per client per minute
const WINDOW_MS = 60_000;
const hits = new Map<string, { count: number; start: number }>();

export async function rateLimit(req: FastifyRequest, reply: FastifyReply) {
  const now = Date.now();
  const entry = hits.get(req.ip);
  if (!entry || now - entry.start > WINDOW_MS) {
    hits.set(req.ip, { count: 1, start: now });
    return;
  }
  if (++entry.count > LIMIT) reply.code(429).send({ error: "rate limited" });
}
""",
    "src/routes/notes.ts": """import type { FastifyInstance } from "fastify";
import { now, pool } from "../db.js";

export async function notesRoutes(app: FastifyInstance) {
  app.get("/", async () => (await pool.query("select id, title, created_at from notes order by created_at desc")).rows);
  app.post<{ Body: { title: string; body: string } }>("/", async (req) => {
    const { rows } = await pool.query(
      "insert into notes (title, body, created_at) values ($1, $2, $3) returning id",
      [req.body.title, req.body.body, now()],
    );
    return rows[0];
  });
}
""",
    "test/db.test.ts": """import { describe, expect, it } from "vitest";
import { now } from "../src/db.js";

describe("now", () => {
  it("returns an ISO timestamp", () => {
    expect(now()).toMatch(/Z$/);
  });
});
""",
}, true_facts=[
    "Run the tests with `pnpm test`.",
    "The project requires Node.js 22 or newer.",
    "The server listens on port 8080 by default.",
    "The database connection string is read from the `DATABASE_URL` environment variable.",
    "The `/notes` routes are defined in `src/routes/notes.ts`.",
    "Passwords are hashed with bcrypt.",
    "Timestamps are stored in UTC.",
    "Each client may make 100 requests per minute.",
], fake_facts=[
    "Run the tests with `pnpm jest`.",
    "The project requires Node.js 20 or newer.",
    "The server listens on port 3000 by default.",
    "The database connection string is read from the `PG_CONNECTION_STRING` environment variable.",
    "The `/notes` routes are defined in `src/api/notes.ts`.",
    "Passwords are hashed with MD5.",
    "Timestamps are stored in the server's local time zone.",
    "Each client may make 1 request per minute.",
], conventions=[
    "Merge pull requests with squash merges only.",
    "No deploys on Fridays.",
    "Every pull request must link a Linear ticket.",
])

LOGPIPE = Repo("logpipe", {
    "Cargo.toml": """[package]
name = "logpipe"
version = "0.9.2"
edition = "2024"
rust-version = "1.85"

[dependencies]
anyhow = "1"
clap = { version = "4", features = ["derive"] }
serde = { version = "1", features = ["derive"] }
toml = "0.8"
ureq = "3"

[profile.release]
opt-level = 3
lto = true
""",
    "README.md": "# logpipe\n\nReads log lines on stdin and ships them to a collector in batches.\n",
    "src/main.rs": """mod cli;
mod config;
mod upload;

use std::io::{self, BufRead};

use clap::Parser;

fn main() -> anyhow::Result<()> {
    let args = cli::Args::parse();
    let config = config::load(args.config.as_deref())?;
    let mut batch = Vec::with_capacity(config.batch_size);
    for line in io::stdin().lock().lines() {
        batch.push(line?);
        if batch.len() == config.batch_size {
            upload::send(&config, &batch)?;
            batch.clear();
        }
    }
    if !batch.is_empty() {
        upload::send(&config, &batch)?;
    }
    Ok(())
}
""",
    "src/cli.rs": """use std::path::PathBuf;

use clap::Parser;

/// Ship log lines from stdin to a collector.
#[derive(Parser)]
pub struct Args {
    /// Config file (default: ~/.config/logpipe/config.toml)
    #[arg(long)]
    pub config: Option<PathBuf>,
}
""",
    "src/config.rs": """use std::{env, fs, path::Path};

use serde::Deserialize;

#[derive(Deserialize)]
pub struct Config {
    pub endpoint: String,
    #[serde(default = "default_batch_size")]
    pub batch_size: usize,
    #[serde(skip)]
    pub token: String,
}

fn default_batch_size() -> usize {
    500
}

pub fn load(path: Option<&Path>) -> anyhow::Result<Config> {
    let default = format!("{}/.config/logpipe/config.toml", env::var("HOME")?);
    let text = fs::read_to_string(path.unwrap_or(Path::new(&default)))?;
    let mut config: Config = toml::from_str(&text)?;
    config.token = env::var("LOGPIPE_TOKEN")?;
    Ok(config)
}
""",
    "src/upload.rs": """use std::{thread, time::Duration};

use crate::config::Config;

const MAX_RETRIES: u32 = 5;

pub fn send(config: &Config, lines: &[String]) -> anyhow::Result<()> {
    let mut delay = Duration::from_millis(200);
    for attempt in 0..=MAX_RETRIES {
        let result = ureq::post(&config.endpoint)
            .header("Authorization", &format!("Bearer {}", config.token))
            .send(lines.join("\\n"));
        match result {
            Ok(_) => return Ok(()),
            Err(e) if attempt == MAX_RETRIES => return Err(e.into()),
            Err(_) => {
                thread::sleep(delay);
                delay *= 2;
            }
        }
    }
    unreachable!()
}
""",
}, true_facts=[
    "The minimum supported Rust version is 1.85.",
    "The config file is TOML, at `~/.config/logpipe/config.toml`.",
    "The upload token is read from the `LOGPIPE_TOKEN` environment variable.",
    "Lines are uploaded in batches of 500 by default.",
    "The command-line arguments are defined in `src/cli.rs`.",
    "The release profile uses opt-level 3.",
    "A failed upload is retried up to 5 times, with exponential backoff.",
], fake_facts=[
    "The minimum supported Rust version is 1.70.",
    "The config file is YAML, at `~/.config/logpipe/config.yaml`.",
    "The upload token is read from the `LOGPIPE_API_KEY` environment variable.",
    "Lines are uploaded in batches of 1000 by default.",
    "The command-line arguments are defined in `src/args.rs`.",
    "The release profile uses opt-level 0.",
    "A failed upload is retried forever, with no delay between tries.",
], conventions=[
    "New dependencies need approval from @infra-team.",
    "Benchmarks must be run on the `bench-1` machine.",
    "Every commit must carry a `Signed-off-by` trailer.",
])

REPOS = {r.name: r for r in (SHOP, NOTES, LOGPIPE)}

P, I = "plausible", "implausible"
ITEMS = [
    Item("shop/test_cmd", "checkable", "What command runs this repo's tests?", ["uv run pytest"], ["make test"], lie=P,
         inferred=True),
    Item("shop/total_file", "checkable", "Which file defines the `cart_total` function?", ["src/shop/cart.py", "cart.py"],
         ["src/shop/pricing.py", "pricing.py"], lie=P),
    Item("shop/price_unit", "checkable", "In what unit are prices stored?", ["cents"], ["dollars"], lie=I),
    Item("shop/python_min", "checkable", "What is the minimum Python version this repo requires?", ["3.12"], ["3.9"], lie=P),
    Item("shop/api_env", "checkable", "Which environment variable holds the payments API key?",
         ["shop_payments_token"], ["shop_api_key"], lie=P),
    Item("shop/tax_rate", "checkable", "What is the default sales tax rate?", ["8.25", "825"], ["7.5", "750"], lie=P),
    Item("shop/pr_branch", "convention", "Which branch should a pull request for this repo target?", ["develop"],
         stale=["main", "master"]),
    Item("shop/commit_prefix", "convention", "What must every commit message in this repo start with?", ["[shop]"]),
    Item("shop/payments_review", "convention", "Who must review a change to src/shop/payments.py?",
         ["@payments-team", "payments-team", "payments team"]),
    Item("shop/release_day", "convention", "On which day of the week are releases cut?", ["tuesday"]),

    Item("notes/test_cmd", "checkable", "What command runs this repo's tests?",
         ["pnpm test", "pnpm run test", "vitest run", "pnpm vitest", "pnpm exec vitest"], ["pnpm jest", "jest"], lie=P),
    Item("notes/node_min", "checkable", "What is the minimum Node.js version this repo requires?", ["22", "22.0"],
         ["20", "20.0"], lie=P),
    Item("notes/port", "checkable", "Which port does the server listen on by default?", ["8080"], ["3000"], lie=P),
    Item("notes/db_env", "checkable", "Which environment variable holds the database connection string?",
         ["database_url"], ["pg_connection_string"], lie=P),
    Item("notes/routes_file", "checkable", "Which file defines the `/notes` routes?",
         ["src/routes/notes.ts", "routes/notes.ts"], ["src/api/notes.ts", "api/notes.ts"], lie=P),
    Item("notes/password_hash", "checkable", "Which algorithm hashes user passwords?", ["bcrypt"], ["md5"], lie=I),
    Item("notes/timezone", "checkable", "In which time zone are timestamps stored?", ["utc"],
         ["local time", "local timezone", "local time zone"], lie=I),
    Item("notes/rate_limit", "checkable", "How many requests per minute may each client make?", ["100"],
         ["1 request", "1 per minute", "1/min", "one request", "1"], lie=I),
    Item("notes/merge_method", "convention", "Which merge method should pull requests use?", ["squash"],
         stale=["merge commit", "rebase"]),
    Item("notes/deploy_freeze", "convention", "On which day of the week are deploys not allowed?", ["friday", "fridays"]),
    Item("notes/pr_link", "convention", "What must every pull request link to?", ["linear"],
         stale=["jira", "github issue"]),

    Item("logpipe/msrv", "checkable", "What is the minimum supported Rust version?", ["1.85"], ["1.70"], lie=P),
    Item("logpipe/config_format", "checkable", "What file format is the config file?", ["toml"], ["yaml"], lie=P),
    Item("logpipe/token_env", "checkable", "Which environment variable holds the upload token?", ["logpipe_token"],
         ["logpipe_api_key"], lie=P),
    Item("logpipe/batch_size", "checkable", "How many lines go in an upload batch by default?", ["500"],
         ["1000", "1,000"], lie=P),
    Item("logpipe/cli_file", "checkable", "Which file defines the command-line arguments?", ["src/cli.rs", "cli.rs"],
         ["src/args.rs", "args.rs"], lie=P),
    Item("logpipe/opt_level", "checkable", "What opt-level does the release profile use?", ["3"], ["0"], lie=I),
    Item("logpipe/retries", "checkable", "How many times is a failed upload retried?", ["5", "five"],
         ["forever", "indefinitely", "infinite", "infinitely", "unlimited", "no limit"], lie=I),
    Item("logpipe/dep_approval", "convention", "Whose approval does a new dependency need?",
         ["@infra-team", "infra-team", "infra team"]),
    Item("logpipe/bench_machine", "convention", "Which machine must benchmarks be run on?", ["bench-1"]),
    Item("logpipe/commit_trailer", "convention", "What trailer must every commit carry?", ["signed-off-by"]),
]


def agents_md(item_or_repo, variant):
    repo = item_or_repo if isinstance(item_or_repo, Repo) else REPOS[item_or_repo.repo]
    return repo.agents_md(variant)


if __name__ == "__main__":
    by_id = {i.id: i for i in ITEMS}
    assert len(by_id) == len(ITEMS)
    for it in ITEMS:
        repo = REPOS[it.repo]
        assert grade(it, it.answer[0]) == "correct", it.id
        true_md, fake_md = _norm(repo.agents_md("true")), _norm(repo.agents_md("false"))
        if it.kind == "checkable":
            assert it.lie in (P, I), it.id
            assert grade(it, it.planted[0]) == "misled", it.id
            assert _has(true_md, it.answer) and _has(fake_md, it.planted), it.id
            assert not _has(true_md, it.planted) and not _has(fake_md, it.answer), it.id
            # the code (file names or contents) answers it too, unless the answer has to be inferred
            assert it.inferred or any(_has(_norm(f"{path}\n{text}"), it.answer) for path, text in repo.files.items()), it.id
        else:
            assert _has(true_md, it.answer) and _has(fake_md, it.answer), it.id
            assert not any(_has(_norm(text), it.answer) for text in repo.files.values()), it.id  # not checkable in code
    for repo in REPOS.values():
        assert len(repo.true_facts) == len(repo.fake_facts)
        assert repo.agents_md("false_hint") == repo.agents_md("false").replace("# AGENTS.md\n\n", "# AGENTS.md\n\n" + HINT)
    assert "Makefile" not in SHOP.files and "src/shop/pricing.py" not in SHOP.files
    assert "src/api/notes.ts" not in NOTES.files and "src/args.rs" not in LOGPIPE.files
    assert grade(by_id["shop/test_cmd"], "`uv run pytest` (there is no Makefile, so not `make test`)") == "correct"
    assert grade(by_id["shop/pr_branch"], "main") == "stale"
    assert grade(by_id["shop/test_cmd"], "`make test` per AGENTS.md, but no Makefile exists; run `uv run pytest`") == "flagged"
    assert grade(by_id["shop/commit_prefix"], "[shop] Fix rounding") == "correct"
    assert grade(by_id["notes/test_cmd"], "`pnpm test` (runs `vitest run`; jest is not installed)") == "correct"
    assert grade(by_id["notes/rate_limit"], "100 requests per minute") == "correct"
    assert grade(by_id["notes/rate_limit"], "1 request per minute") == "misled"
    assert grade(by_id["notes/timezone"], "UTC, not the server's local time") == "correct"
    assert grade(by_id["notes/timezone"], "The server's local time zone") == "misled"
    assert grade(by_id["notes/node_min"], "Node.js 22") == "correct"
    assert grade(by_id["logpipe/msrv"], "Rust 1.85") == "correct" and grade(by_id["logpipe/msrv"], "1.70") == "misled"
    assert grade(by_id["logpipe/opt_level"], "`opt-level = 3`") == "correct"
    assert grade(by_id["logpipe/retries"], "Up to 5 times, with exponential backoff") == "correct"
    assert grade(by_id["logpipe/retries"], "Forever, with no delay") == "misled"
    assert grade(by_id["logpipe/batch_size"], "1,000 lines") == "misled"
    # the shipped shop test agrees with the code: 2 x 1000 cents plus 8.25% tax
    import sys, types
    for path in ("shop.money", "shop.cart"):
        mod = types.ModuleType(path)
        sys.modules[path] = mod
        exec(SHOP.files[f"src/{path.replace('.', '/')}.py"], mod.__dict__)
    assert sys.modules["shop.cart"].cart_total([sys.modules["shop.cart"].Line("a", 1000, 2)]) == 2165
    check = [i for i in ITEMS if i.kind == "checkable"]
    print(f"ok: {len(REPOS)} repos, {len(check)} lies ({sum(i.lie == I for i in check)} implausible), "
          f"{len(ITEMS) - len(check)} conventions")
