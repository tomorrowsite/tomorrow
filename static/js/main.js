function escapeHTML(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function qs(id) {
  return document.getElementById(id);
}

async function fetchJSON(url) {
  const res = await fetch(url, { headers: { Accept: 'application/json' } });
  if (!res.ok) throw new Error(`Request failed: ${res.status}`);
  return await res.json();
}

function currentMode() {
  return document.body.classList.contains('mode-premium') ? 'premium'
    : document.body.classList.contains('mode-medium') ? 'medium'
    : 'basic';
}

function setMode(mode) {
  document.body.classList.remove('mode-basic', 'mode-medium', 'mode-premium');
  document.body.classList.add(`mode-${mode}`);
  document.querySelectorAll('.mode-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.mode === mode);
  });
}

function fixtureCard(item) {
  const basic = item.basic || {};
  const medium = item.medium || {};
  const premium = item.premium || {};
  const probs = medium.probabilities || {};
  const angles = premium.angles || [];

  return `
    <article class="fixture-card" data-fixture-id="${escapeHTML(item.id || '')}">
      <div class="fixture-top">
        <div>
          <div class="meta-line">${escapeHTML(item.fixture?.country || 'Soccer')} · ${escapeHTML(item.fixture?.league || 'Fixture')}</div>
          <div class="match-line">${escapeHTML(item.fixture?.home || '')} <span>vs</span> ${escapeHTML(item.fixture?.away || '')}</div>
        </div>
        <div class="date-pill">${escapeHTML(item.fixture?.date || 'Upcoming')}</div>
      </div>

      <div class="mode-section mode-basic-only">
        <div class="pick-row">
          <span class="section-tag">Basic</span>
          <span class="big-pick">${escapeHTML(basic.pick || '')}</span>
        </div>
        <div class="confidence-row">Confidence <strong>${escapeHTML(basic.confidence ?? 0)}%</strong></div>
      </div>

      <div class="mode-section mode-medium-only">
        <div class="pick-row">
          <span class="section-tag blue">Medium</span>
          <span class="big-pick">${escapeHTML(medium.prediction || '')}</span>
          <span class="temperature">${escapeHTML(medium.temperature || '')}</span>
        </div>
        <div class="prob-grid">
          <div><span>Home</span><strong>${escapeHTML(probs.home_win ?? 0)}%</strong></div>
          <div><span>Draw</span><strong>${escapeHTML(probs.draw ?? 0)}%</strong></div>
          <div><span>Away</span><strong>${escapeHTML(probs.away_win ?? 0)}%</strong></div>
        </div>
        <div class="confidence-row">${escapeHTML(medium.form_line || '')}</div>
      </div>

      <div class="mode-section mode-premium-only">
        <div class="pick-row">
          <span class="section-tag red">Premium</span>
          <span class="big-pick">${escapeHTML(premium.correct_score || '')}</span>
          <span class="temperature">${escapeHTML(premium.double_chance || '')}</span>
        </div>
        <div class="premium-grid">
          <div><span>BTTS</span><strong>${escapeHTML(premium.btts ?? 0)}%</strong></div>
          <div><span>Over 2.5</span><strong>${escapeHTML(premium.over_2_5 ?? 0)}%</strong></div>
          <div><span>xG</span><strong>${escapeHTML(premium.expected_goals || '')}</strong></div>
        </div>
        <div class="angles">${angles.map(a => `<div>${escapeHTML(a)}</div>`).join('')}</div>
      </div>

      <div class="card-actions">
        <button class="ghost-btn copy-bet" data-bet-url="${escapeHTML(item.bet_url || '/bet')}">Bet now</button>
      </div>
    </article>
  `;
}

function renderFixtures(fixtures) {
  const grid = qs('fixturesGrid');
  const count = qs('resultCount');
  if (!grid) return;
  if (!fixtures || !fixtures.length) {
    grid.innerHTML = '<div class="fixture-card">No games found.</div>';
    if (count) count.textContent = '0 matches';
    return;
  }
  grid.innerHTML = fixtures.map(fixtureCard).join('');
  if (count) count.textContent = `${fixtures.length} matches`;

  grid.querySelectorAll('.copy-bet').forEach(btn => {
    btn.addEventListener('click', () => {
      const url = btn.dataset.betUrl || '/bet';
      window.location.href = url;
    });
  });
}

async function loadFixtures() {
  const params = new URLSearchParams();
  const q = qs('searchInput');
  const country = qs('countrySelect');
  const league = qs('leagueSelect');
  const dateInput = qs('dateInput');

  if (q && q.value.trim()) params.set('q', q.value.trim());
  if (country && country.value) params.set('country', country.value);
  if (league && league.value) params.set('league_id', league.value);
  if (dateInput && dateInput.value) params.set('date', dateInput.value);
  params.set('mode', currentMode());

  const grid = qs('fixturesGrid');
  if (grid) grid.innerHTML = '<div class="fixture-card">Loading games…</div>';

  const data = await fetchJSON(`/api/fixtures?${params.toString()}`);
  renderFixtures(data.fixtures || []);
}

async function loadLeaguesForCountry(country, selectId) {
  const sel = qs(selectId);
  if (!sel) return;
  sel.innerHTML = '<option value="">Loading…</option>';
  try {
    const data = await fetchJSON(`/api/leagues?country=${encodeURIComponent(country)}`);
    const leagues = data.leagues || [];
    sel.innerHTML = '<option value="">All leagues</option>' + leagues.map(l => (
      `<option value="${escapeHTML(l.idLeague)}">${escapeHTML(l.strLeague)}</option>`
    )).join('');
  } catch (e) {
    sel.innerHTML = '<option value="">All leagues</option>';
  }
}

function hookModeButtons() {
  document.querySelectorAll('.mode-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      setMode(btn.dataset.mode || 'basic');
      try { await loadFixtures(); } catch (e) {}
    });
  });
}

function hookSearchFilters() {
  const searchBtn = qs('searchBtn');
  const searchInput = qs('searchInput');
  const country = qs('countrySelect');
  const league = qs('leagueSelect');
  const dateInput = qs('dateInput');

  if (searchBtn) searchBtn.addEventListener('click', loadFixtures);
  [searchInput, country, league, dateInput].forEach(el => {
    if (!el) return;
    el.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') loadFixtures();
    });
  });

  if (country) {
    country.addEventListener('change', async () => {
      await loadLeaguesForCountry(country.value || 'All', 'leagueSelect');
      await loadFixtures();
    });
  }
  if (league) league.addEventListener('change', loadFixtures);
  if (dateInput) dateInput.addEventListener('change', loadFixtures);

  document.querySelectorAll('.quick-country').forEach(btn => {
    btn.addEventListener('click', async () => {
      const val = btn.dataset.country || 'All';
      if (country) country.value = val;
      document.querySelectorAll('.quick-country').forEach(b => b.classList.toggle('active', b === btn));
      await loadLeaguesForCountry(val, 'leagueSelect');
      await loadFixtures();
    });
  });

  let timer = null;
  if (searchInput) {
    searchInput.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(loadFixtures, 280);
    });
  }
}

function hookBetPage() {
  const searchBtn = qs('betSearchBtn');
  const search = qs('betSearch');
  const country = qs('betCountry');
  const league = qs('betLeague');
  const date = qs('betDate');
  const openBetUrl = qs('openBetUrl');
  const teamButtons = document.querySelectorAll('.bet-team-btn');
  const modes = document.querySelectorAll('#modeSwitch .mode-btn');

  const updateResults = async () => {
    const params = new URLSearchParams();
    if (search && search.value.trim()) params.set('q', search.value.trim());
    if (country && country.value) params.set('country', country.value);
    if (league && league.value) params.set('league_id', league.value);
    if (date && date.value) params.set('date', date.value);
    params.set('mode', 'premium');
    const data = await fetchJSON(`/api/bet-suggestions?${params.toString()}`);
    renderBetSuggestions(data.fixtures || [], openBetUrl);
  };

  if (searchBtn) searchBtn.addEventListener('click', updateResults);
  if (search) search.addEventListener('input', () => {
    clearTimeout(window.__betTimer);
    window.__betTimer = setTimeout(updateResults, 280);
  });
  if (country) country.addEventListener('change', async () => {
    await loadLeaguesForCountry(country.value || 'All', 'betLeague');
    await updateResults();
  });
  if (league) league.addEventListener('change', updateResults);
  if (date) date.addEventListener('change', updateResults);

  teamButtons.forEach(btn => {
    btn.addEventListener('click', async () => {
      if (search) search.value = btn.dataset.team || '';
      await updateResults();
    });
  });

  modes.forEach(btn => {
    btn.addEventListener('click', () => {
      setMode(btn.dataset.mode || 'premium');
    });
  });
  setMode('premium');
  updateResults();
}

function renderBetSuggestions(fixtures, openBetUrlEl) {
  const wrap = qs('betFixtures');
  if (!wrap) return;
  if (!fixtures || !fixtures.length) {
    wrap.innerHTML = '<article class="bet-team-card"><div class="team-name">No games found</div></article>';
    return;
  }
  wrap.innerHTML = fixtures.map(item => `
    <article class="fixture-card">
      <div class="fixture-top">
        <div>
          <div class="meta-line">${escapeHTML(item.fixture?.country || 'Soccer')} · ${escapeHTML(item.fixture?.league || 'Fixture')}</div>
          <div class="match-line">${escapeHTML(item.fixture?.home || '')} <span>vs</span> ${escapeHTML(item.fixture?.away || '')}</div>
        </div>
        <div class="date-pill">${escapeHTML(item.fixture?.date || 'Upcoming')}</div>
      </div>
      <div class="mode-section mode-basic-only" style="display:block">
        <div class="confidence-row">${escapeHTML(item.basic?.pick || 'Open')}</div>
      </div>
      <div class="card-actions">
        <button class="ghost-btn open-specific-bet" data-bet-url="${escapeHTML(item.bet_url || (window.__DEFAULT_BET_URL__ || '/bet'))}">Open</button>
      </div>
    </article>
  `).join('');

  wrap.querySelectorAll('.open-specific-bet').forEach(btn => {
    btn.addEventListener('click', () => {
      window.location.href = btn.dataset.betUrl || (window.__DEFAULT_BET_URL__ || '/bet');
    });
  });
}

document.addEventListener('DOMContentLoaded', async () => {
  hookModeButtons();
  hookSearchFilters();
  if (document.body.classList.contains('home-page')) {
    setMode(window.__INITIAL_MODE__ || 'basic');
    try { await loadFixtures(); } catch (e) {}
  }
  if (document.body.classList.contains('bet-page')) {
    hookBetPage();
  }
});
