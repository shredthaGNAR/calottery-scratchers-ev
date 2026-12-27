"""Render GameStats rankings as a table, CSV, or standalone HTML page."""

from __future__ import annotations

import csv
import html
import io
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .analysis import GameStats

COLUMNS = [
    ("game_number", "Game #"),
    ("name", "Name"),
    ("price", "Price"),
    ("remaining_return_pct", "Remaining EV %"),
    ("original_return_pct", "Original EV %"),
    ("edge_pct", "Edge (pp)"),
    ("remaining_fraction_est", "Est. % tickets left"),
    ("top_prize_remaining", "Top prizes left"),
    ("top_prize_total", "Top prizes total"),
]


def _row_values(s: GameStats) -> list[str]:
    return [
        str(s.game_number),
        s.name,
        f"${s.price:.0f}",
        f"{s.remaining_return_pct:.1f}%",
        f"{s.original_return_pct:.1f}%",
        f"{s.edge_pct:+.1f}",
        f"{s.remaining_fraction_est * 100:.1f}%",
        str(s.top_prize_remaining),
        str(s.top_prize_total),
    ]


def to_text_table(stats: list[GameStats]) -> str:
    headers = [h for _, h in COLUMNS]
    rows = [_row_values(s) for s in stats]
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
              for i, h in enumerate(headers)]

    def fmt_row(cells: list[str]) -> str:
        return "  ".join(c.ljust(w) for c, w in zip(cells, widths))

    lines = [fmt_row(headers), fmt_row(["-" * w for w in widths])]
    lines.extend(fmt_row(r) for r in rows)
    return "\n".join(lines)


def to_csv(stats: list[GameStats]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([h for _, h in COLUMNS])
    for s in stats:
        writer.writerow(_row_values(s))
    return buf.getvalue()


STYLES_DIR = Path(__file__).parent / "styles"
# Design-system stylesheets, in load order: tokens (CSS variables per theme),
# then the .sev-* component classes that read them.
STYLESHEETS = ("tokens.css", "bundle.css")


def _inline_styles() -> str:
    return "\n".join((STYLES_DIR / name).read_text() for name in STYLESHEETS)


SITE_URL = "https://www.calottery.com"
# Below this share of tickets left, estimates swing too much to headline a game.
MIN_FRACTION_FOR_PICK = 0.2

_SCRIPT = """
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var table = document.querySelector('.sev-table');
  var body = table.tBodies[0];
  var rows = Array.prototype.slice.call(body.rows);
  var heads = Array.prototype.slice.call(table.tHead.rows[0].cells);
  var search = $('q'), price = $('price'), sort = $('sort'), cvd = $('cvd');
  var col = 3, dir = -1;

  function apply() {
    var q = search.value.trim().toLowerCase(), shown = 0;
    rows.forEach(function (row) {
      var ok = (!q || row.dataset.search.indexOf(q) !== -1) &&
               (!price.value || row.dataset.price === price.value);
      row.hidden = !ok;
      if (ok) shown++;
    });
    $('count').textContent = shown + ' of ' + rows.length + ' games';
  }

  function order(c, d) {
    col = c; dir = d;
    rows.sort(function (a, b) {
      var x = a.cells[c].dataset.v, y = b.cells[c].dataset.v;
      var n = Number(x) - Number(y);
      return d * (isNaN(n) ? x.localeCompare(y) : n);
    });
    rows.forEach(function (row) { body.appendChild(row); });
    heads.forEach(function (th, i) {
      if (i === c) th.setAttribute('aria-sort', d > 0 ? 'ascending' : 'descending');
      else th.removeAttribute('aria-sort');
    });
  }

  heads.forEach(function (th, i) {
    th.querySelector('button').addEventListener('click', function () {
      // Names and odds read best smallest-first; everything else largest-first.
      var first = (i === 1 || i === 6) ? 1 : -1;
      order(i, col === i ? -dir : first);
      sort.value = '';
    });
  });
  sort.addEventListener('change', function () {
    if (!sort.value) return;
    var parts = sort.value.split(':');
    order(Number(parts[0]), Number(parts[1]));
  });
  search.addEventListener('input', apply);
  price.addEventListener('change', apply);

  var dark = window.matchMedia('(prefers-color-scheme: dark)');
  function theme() {
    if (cvd.checked) document.documentElement.dataset.theme = dark.matches ? 'dark-cvd' : 'light-cvd';
    else delete document.documentElement.dataset.theme;
  }
  try { cvd.checked = localStorage.getItem('sev-cvd') === '1'; } catch (e) {}
  cvd.addEventListener('change', function () {
    try { localStorage.setItem('sev-cvd', cvd.checked ? '1' : '0'); } catch (e) {}
    theme();
  });
  dark.addEventListener('change', theme);
  theme();
  apply();

  var age = Date.now() - Date.parse($('updated').getAttribute('datetime'));
  if (age > 2 * 86400000) $('stale').hidden = false;
})();
"""

_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>CA Lottery Scratchers -- Expected Value Ranking</title>
<style>
{styles}
</style>
</head>
<body class="sev-report">
<h1 class="sev-title">CA Lottery Scratchers -- Expected Value Ranking</h1>
<p class="sev-updated">Updated <time id="updated" datetime="{generated_at}">{updated}</time></p>
<p class="sev-disclaimer" id="stale" hidden>
  <strong>This data is more than two days old.</strong> The daily update may have stopped.
</p>
<p class="sev-disclaimer">
  <strong>Every game here loses money on average.</strong> These are estimates from the
  lottery's published prize counts. They compare games and cannot tell which ticket wins.
  Gambling problem? Call or text 1-800-GAMBLER.
</p>
<h2 class="sev-subtitle">Highest estimate at each price</h2>
<ul class="sev-picks">
{picks}
</ul>
<h2 class="sev-subtitle">All games on sale</h2>
<div class="sev-controls">
  <label>Search <input id="q" type="search" placeholder="Name or game number"></label>
  <label>Price <select id="price"><option value="">All</option>{price_options}</select></label>
  <label>Sort <select id="sort">
    <option value="3:-1">Expected return</option>
    <option value="5:-1">Change since launch</option>
    <option value="6:1">Best odds of any prize</option>
    <option value="8:-1">Top prizes left</option>
    <option value="2:1">Price, low to high</option>
    <option value="">Column header</option>
  </select></label>
  <label><input id="cvd" type="checkbox"> Colour-blind safe</label>
  <span id="count" aria-live="polite"></span>
</div>
<table class="sev-table">
<thead><tr>{header_cells}</tr></thead>
<tbody>
{body_rows}
</tbody>
</table>
<details class="sev-footer">
<summary>How to read this</summary>
<p><strong>Expected return</strong> is the average amount paid back per dollar, using prizes
not yet claimed. <strong>At launch</strong> is the same figure for the full prize pool.
<strong>Change</strong> is the difference in percentage points.</p>
<p>Prizes count at face value, before tax, with annuities undiscounted, so real returns are
lower. A rare top prize makes up part of each average that most buyers will never see.
Tickets left is estimated and assumes unclaimed small prizes track unsold tickets.</p>
</details>
<footer class="sev-footer">Source: calottery.com public scratchers API. Games no longer on sale are left out.</footer>
<script>{script}</script>
</body>
</html>
"""

_HTML_HEADERS = [
    "Game #", "Name", "Price", "Expected return", "At launch", "Change",
    "Odds of any prize", "Tickets left", "Top prizes left",
]


def _game_link(s: GameStats) -> str:
    name = html.escape(s.name)
    # Only link site-relative paths, so the data can't inject another scheme or host.
    if not s.product_page.startswith("/") or s.product_page.startswith("//"):
        return name
    return f'<a href="{SITE_URL}{quote(s.product_page, safe="/$")}">{name}</a>'


def _html_row(s: GameStats) -> str:
    edge_class = "sev-positive" if s.edge_pct >= 0 else "sev-negative"
    odds = f"1 in {s.win_odds:.2f}" if s.win_odds else "n/a"
    cells = [  # (sort value, visible HTML, class)
        (s.game_number, str(s.game_number), ""),
        (s.name.lower(), _game_link(s), ""),
        (s.price, f"${s.price:.0f}", ""),
        (s.remaining_return_pct, f"{s.remaining_return_pct:.1f}%", ""),
        (s.original_return_pct, f"{s.original_return_pct:.1f}%", ""),
        (s.edge_pct, f"{s.edge_pct:+.1f}", edge_class),
        (s.win_odds or 9999, odds, ""),
        (s.remaining_fraction_est, f"{s.remaining_fraction_est * 100:.0f}%", ""),
        (s.top_prize_remaining, f"{s.top_prize_remaining:,} of {s.top_prize_total:,}", ""),
    ]
    tds = "".join(
        f'<td data-v="{html.escape(str(value))}" data-label="{label}"'
        + (f' class="{css}"' if css else "")
        + f"><span>{shown}</span></td>"
        for label, (value, shown, css) in zip(_HTML_HEADERS, cells)
    )
    search = html.escape(f"{s.name} {s.game_number}".lower())
    return f'<tr data-price="{s.price:.0f}" data-search="{search}">{tds}</tr>'


def _picks(stats: list[GameStats]) -> str:
    best: dict[float, GameStats] = {}
    for s in sorted(stats, key=lambda s: s.remaining_return_pct, reverse=True):
        if s.remaining_fraction_est >= MIN_FRACTION_FOR_PICK:
            best.setdefault(s.price, s)
    return "\n".join(
        f'<li class="sev-card"><span class="sev-card-price">${price:.0f}</span> {_game_link(s)}'
        f"<strong>{s.remaining_return_pct:.1f}%</strong>"
        f"<small>expected return &middot; {s.top_prize_remaining:,} top "
        f"{'prize' if s.top_prize_remaining == 1 else 'prizes'} left</small></li>"
        for price, s in sorted(best.items())
    )


def _format_time(generated_at: str) -> str:
    when = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    local = when.astimezone(ZoneInfo("America/Los_Angeles"))
    return f"{local:%b} {local.day}, {local.year}, {local.hour % 12 or 12}:{local:%M %p} Pacific"


def to_html(stats: list[GameStats], generated_at: str) -> str:
    header_cells = "".join(
        f'<th scope="col"><button type="button">{html.escape(h)}</button></th>'
        for h in _HTML_HEADERS
    )
    price_options = "".join(
        f'<option value="{p:.0f}">${p:.0f}</option>' for p in sorted({s.price for s in stats})
    )
    return _HTML_TEMPLATE.format(
        styles=_inline_styles(),
        generated_at=html.escape(generated_at),
        updated=_format_time(generated_at),
        picks=_picks(stats),
        price_options=price_options,
        header_cells=header_cells,
        body_rows="\n".join(_html_row(s) for s in stats),
        script=_SCRIPT,
    )


def write_html(stats: list[GameStats], path: Path, generated_at: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(to_html(stats, generated_at))
