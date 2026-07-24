// PROTOTYPE — interaction scaffolding only. Do not promote this file to production.

const variants = {
  A: { name: "引導旅程", note: "一次只做一個清楚決定" },
  B: { name: "音樂庫工作台", note: "資料密度高、方便重複操作" },
  C: { name: "視覺流程板", note: "所有歌曲狀態同時可見" },
};

const createInitialState = () => ({
  query: "Beyond 海闊天空",
  hasSearched: true,
  selectedResultId: "r1",
  results: [
    {
      id: "r1",
      title: "海闊天空",
      artist: "Beyond",
      version: "Official Music Video",
      channel: "BeyondVEVO",
      duration: "5:27",
      badge: "官方",
      accent: "sunset",
    },
    {
      id: "r2",
      title: "海闊天空",
      artist: "Beyond",
      version: "Live 1993",
      channel: "華納音樂香港",
      duration: "6:03",
      badge: "現場",
      accent: "violet",
    },
    {
      id: "r3",
      title: "海闊天空",
      artist: "Beyond",
      version: "Lyrics / 歌詞版",
      channel: "Cantopop Archive",
      duration: "5:24",
      badge: "歌詞版",
      accent: "mint",
    },
  ],
  queue: [
    {
      id: "q1",
      resultId: "r1",
      title: "海闊天空",
      artist: "Beyond",
      version: "Official Music Video",
      status: "downloading",
      progress: 68,
      lyrics: "waiting",
      offset: 0,
    },
    {
      id: "q2",
      resultId: "r4",
      title: "喜帖街",
      artist: "謝安琪",
      version: "Official Audio",
      status: "lyrics-review",
      progress: 100,
      lyrics: "needs_review",
      offset: 0.5,
    },
  ],
  library: [
    {
      id: "l1",
      title: "富士山下",
      artist: "陳奕迅",
      duration: "4:19",
      lyrics: "verified",
      selected: true,
    },
    {
      id: "l2",
      title: "明年今日",
      artist: "陳奕迅",
      duration: "3:26",
      lyrics: "missing",
      selected: false,
    },
  ],
  usb: {
    name: "NO NAME",
    format: "FAT32",
    free: "29.7 GB",
    exportStatus: "idle",
  },
  inspectorOpen: window.innerWidth > 720,
});

let state = createInitialState();
let currentVariant = getVariant();

const statusCopy = {
  ready: "等待下載",
  downloading: "下載 MP3",
  "lyrics-review": "歌詞要確認",
  complete: "已加入音樂庫",
};

const lyricsCopy = {
  waiting: "等待比對",
  needs_review: "時間軸要確認",
  verified: "歌詞已同步",
  missing: "沒有歌詞",
};

function getVariant() {
  const value = new URLSearchParams(location.search).get("variant")?.toUpperCase();
  return variants[value] ? value : "A";
}

function selectedResult() {
  return state.results.find((result) => result.id === state.selectedResultId);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function icon(name) {
  const icons = {
    search:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"></circle><path d="m16 16 4 4"></path></svg>',
    music:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V5l10-2v13"></path><circle cx="6" cy="18" r="3"></circle><circle cx="16" cy="16" r="3"></circle></svg>',
    usb:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v14"></path><path d="m9 6 3-3 3 3"></path><path d="M12 11H7v4"></path><circle cx="7" cy="17" r="2"></circle><path d="M12 9h5v3"></path><rect x="16" y="12" width="2" height="2"></rect></svg>',
    check:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"></path></svg>',
    warning:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 2.8 20h18.4L12 3Z"></path><path d="M12 9v4"></path><path d="M12 17h.01"></path></svg>',
    play:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m8 5 11 7-11 7V5Z"></path></svg>',
    library:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h4v14H4zM10 5h4v14h-4zM16 7h4v12h-4z"></path></svg>',
    plus:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"></path></svg>',
    tune:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"></path><circle cx="16" cy="7" r="2"></circle><circle cx="8" cy="17" r="2"></circle></svg>',
  };
  return `<span class="icon">${icons[name]}</span>`;
}

function brand() {
  return `
    <a class="brand" href="/prototype/core-flow?variant=${currentVariant}" aria-label="Song Hub">
      <span class="brand-mark">${icon("music")}</span>
      <span><strong>Song Hub</strong><small>廣東歌收藏工具</small></span>
    </a>
  `;
}

function render() {
  document.body.dataset.variant = currentVariant;
  const renderer = { A: renderVariantA, B: renderVariantB, C: renderVariantC };
  document.querySelector("#app").innerHTML = renderer[currentVariant]();
  document.querySelector("#prototype-state").innerHTML = renderStateInspector();
  document.querySelector("#prototype-state").classList.toggle("is-closed", !state.inspectorOpen);
  document.querySelector("#prototype-switcher").innerHTML = renderSwitcher();
}

function resultArtwork(result, size = "") {
  return `
    <div class="result-art ${result.accent} ${size}">
      <span class="art-note">♪</span>
      <span class="art-duration">${result.duration}</span>
      <span class="art-play">${icon("play")}</span>
    </div>
  `;
}

function renderVariantA() {
  const chosen = selectedResult();
  const reviewJob = state.queue.find((job) => job.status === "lyrics-review");
  const activeJob = state.queue.find((job) => job.status === "downloading");
  return `
    <main class="prototype-page variant-a">
      <header class="a-header">
        ${brand()}
        <div class="a-stepper" aria-label="流程">
          <span class="is-active"><b>1</b>找歌曲</span>
          <i></i>
          <span><b>2</b>確認歌詞</span>
          <i></i>
          <span><b>3</b>放入 USB</span>
        </div>
        <button class="quiet-button" data-action="reset">重設示範</button>
      </header>

      <section class="a-hero">
        <div>
          <span class="eyebrow">第一步 · 揀啱版本</span>
          <h1>你今日想帶邊首歌上車？</h1>
          <p>搜尋歌名或歌手，也可以直接貼上 YouTube 網址。</p>
        </div>
        <form class="search-box search-box-large" data-action="search">
          ${icon("search")}
          <input class="search-input" value="${escapeHtml(state.query)}" aria-label="搜尋歌名、歌手或 YouTube 網址" />
          <button type="submit">搜尋</button>
        </form>
      </section>

      <section class="a-content">
        <div class="a-results">
          <div class="section-heading">
            <div>
              <span class="eyebrow">搜尋結果</span>
              <h2>「${escapeHtml(state.query)}」的 3 個版本</h2>
            </div>
            <span class="hint">請根據頻道、長度和版本選擇</span>
          </div>
          <div class="result-list">
            ${state.results
              .map(
                (result) => `
                  <button class="a-result ${result.id === state.selectedResultId ? "is-selected" : ""}" data-action="select-result" data-id="${result.id}">
                    ${resultArtwork(result)}
                    <span class="result-copy">
                      <span class="result-topline"><em>${result.badge}</em>${result.version}</span>
                      <strong>${result.title}</strong>
                      <span>${result.artist} · ${result.channel}</span>
                    </span>
                    <span class="radio-dot"></span>
                  </button>
                `,
              )
              .join("")}
          </div>
        </div>

        <aside class="a-decision">
          <span class="eyebrow">已選版本</span>
          ${resultArtwork(chosen, "large")}
          <div class="decision-copy">
            <span class="badge">${chosen.badge}</span>
            <h2>${chosen.title}</h2>
            <p>${chosen.artist} · ${chosen.version}</p>
            <dl>
              <div><dt>頻道</dt><dd>${chosen.channel}</dd></div>
              <div><dt>長度</dt><dd>${chosen.duration}</dd></div>
              <div><dt>輸出</dt><dd>MP3 + 同名 LRC</dd></div>
            </dl>
          </div>
          <button class="primary-button full" data-action="add-queue">${icon("plus")}加入下載列</button>
          <p class="microcopy">下一步才會下載；這裡不會自動選版本。</p>
        </aside>
      </section>

      <section class="a-now">
        <div class="now-title">
          <span>${icon("tune")}</span>
          <div><strong>進行中的工作</strong><small>${state.queue.length} 首歌留在本機記憶體</small></div>
        </div>
        ${
          activeJob
            ? `<div class="now-job">
                <span><strong>${activeJob.title}</strong><small>${statusCopy[activeJob.status]} · ${activeJob.progress}%</small></span>
                <div class="progress"><i style="width:${activeJob.progress}%"></i></div>
                <button data-action="advance-job" data-id="${activeJob.id}">完成下載</button>
              </div>`
            : `<span class="empty-note">目前沒有下載中的歌曲</span>`
        }
        ${
          reviewJob
            ? `<div class="review-alert">
                ${icon("warning")}
                <span><strong>${reviewJob.title} 的歌詞需要確認</strong><small>目前整體偏移 +${reviewJob.offset.toFixed(1)} 秒</small></span>
                <button data-action="approve-lyrics" data-id="${reviewJob.id}">打開並確認</button>
              </div>`
            : ""
        }
      </section>
      <div class="prototype-spacer"></div>
    </main>
  `;
}

function renderVariantB() {
  const chosen = selectedResult();
  const selectedCount = state.library.filter((track) => track.selected).length;
  return `
    <main class="prototype-page variant-b">
      <aside class="b-sidebar">
        ${brand()}
        <nav class="b-nav">
          <button class="is-active">${icon("library")}音樂庫 <em>${state.library.length}</em></button>
          <button>${icon("search")}搜尋歌曲</button>
          <button>${icon("tune")}下載工作 <em>${state.queue.length}</em></button>
          <button>${icon("usb")}USB 匯出</button>
        </nav>
        <div class="usb-mini">
          <span class="status-dot"></span>
          <div><strong>${state.usb.name}</strong><small>${state.usb.format} · 尚餘 ${state.usb.free}</small></div>
        </div>
      </aside>

      <section class="b-main">
        <header class="b-header">
          <div><span class="eyebrow">音樂庫工作台</span><h1>我的廣東歌</h1></div>
          <form class="b-search" data-action="search">
            ${icon("search")}
            <input class="search-input" value="${escapeHtml(state.query)}" aria-label="搜尋歌名、歌手或 YouTube 網址" />
            <button type="submit">搜尋 YouTube</button>
          </form>
          <button class="avatar" aria-label="本機使用者">BW</button>
        </header>

        <div class="b-stats">
          <article><span>音樂庫</span><strong>${state.library.length}</strong><small>首本機歌曲</small></article>
          <article><span>下載工作</span><strong>${state.queue.length}</strong><small>首處理中</small></article>
          <article class="attention"><span>要你確認</span><strong>${state.queue.filter((job) => job.status === "lyrics-review").length}</strong><small>份歌詞時間軸</small></article>
          <article><span>已選匯出</span><strong>${selectedCount}</strong><small>首等待 USB</small></article>
        </div>

        <div class="b-workspace">
          <section class="b-table-panel">
            <div class="panel-heading">
              <div><h2>音樂庫</h2><p>MP3 和同名 LRC 保存在本機</p></div>
              <div class="segmented"><button class="is-active">全部</button><button>歌詞要處理</button></div>
            </div>
            <div class="library-table">
              <div class="table-row table-head">
                <span></span><span>歌曲</span><span>歌手</span><span>歌詞</span><span>長度</span>
              </div>
              ${state.library
                .map(
                  (track) => `
                    <button class="table-row" data-action="toggle-track" data-id="${track.id}">
                      <span class="check-box ${track.selected ? "is-checked" : ""}">${track.selected ? icon("check") : ""}</span>
                      <span class="song-cell"><b class="tiny-cover">${track.title.slice(0, 1)}</b><strong>${track.title}</strong></span>
                      <span>${track.artist}</span>
                      <span><em class="lyric-pill ${track.lyrics}">${lyricsCopy[track.lyrics]}</em></span>
                      <span>${track.duration}</span>
                    </button>
                  `,
                )
                .join("")}
            </div>
            <div class="table-footer">
              <span>已選 ${selectedCount} 首</span>
              <button class="primary-button" data-action="export-usb">${icon("usb")}${state.usb.exportStatus === "done" ? "已核對 USB 檔案" : "匯出到 NO NAME"}</button>
            </div>
          </section>

          <aside class="b-rail">
            <div class="panel-heading compact"><div><h2>搜尋結果</h2><p>${escapeHtml(state.query)}</p></div><span>3</span></div>
            <div class="b-result-list">
              ${state.results
                .map(
                  (result) => `
                    <button class="b-result ${result.id === state.selectedResultId ? "is-selected" : ""}" data-action="select-result" data-id="${result.id}">
                      ${resultArtwork(result, "small")}
                      <span><em>${result.badge}</em><strong>${result.title}</strong><small>${result.version}<br>${result.channel}</small></span>
                    </button>
                  `,
                )
                .join("")}
            </div>
            <div class="b-selection">
              <span>準備加入</span>
              <strong>${chosen.title} · ${chosen.version}</strong>
              <small>${chosen.channel} · ${chosen.duration}</small>
              <button data-action="add-queue">${icon("plus")}加入下載工作</button>
            </div>
            <div class="b-queue">
              <div class="queue-heading"><strong>下載工作</strong><span>${state.queue.length}</span></div>
              ${state.queue
                .map(
                  (job) => `
                    <button class="queue-line" data-action="${job.status === "lyrics-review" ? "approve-lyrics" : "advance-job"}" data-id="${job.id}">
                      <i class="${job.status}"></i>
                      <span><strong>${job.title}</strong><small>${statusCopy[job.status]}</small></span>
                      <em>${job.status === "downloading" ? `${job.progress}%` : "›"}</em>
                    </button>
                  `,
                )
                .join("")}
            </div>
          </aside>
        </div>
      </section>
      <div class="prototype-spacer"></div>
    </main>
  `;
}

function renderVariantC() {
  const chosen = selectedResult();
  const reviewJobs = state.queue.filter((job) => job.status === "lyrics-review");
  const downloadJobs = state.queue.filter((job) => job.status !== "lyrics-review");
  const selectedTracks = state.library.filter((track) => track.selected);
  return `
    <main class="prototype-page variant-c">
      <header class="c-header">
        ${brand()}
        <div class="c-heading"><span class="live-dot"></span><strong>本機流程</strong><small>所有步驟一眼看清</small></div>
        <form class="c-search" data-action="search">
          ${icon("search")}
          <input class="search-input" value="${escapeHtml(state.query)}" aria-label="搜尋歌名、歌手或 YouTube 網址" />
          <button type="submit">新增歌曲</button>
        </form>
        <button class="quiet-button dark" data-action="reset">清空示範</button>
      </header>

      <section class="c-summary">
        <div><span>今日流程</span><strong>${state.queue.length + state.library.length} 首歌</strong></div>
        <p>由左到右移動。需要你判斷的項目會用橙色標示。</p>
        <div class="summary-key"><span><i class="mint-dot"></i>系統處理</span><span><i class="orange-dot"></i>等你確認</span></div>
      </section>

      <section class="pipeline">
        <div class="pipeline-column discover">
          <div class="column-heading">
            <span><b>1</b><strong>揀版本</strong></span>
            <em>${state.results.length}</em>
          </div>
          <p class="column-note">同一首歌可能有多個錄音，先選清楚。</p>
          <div class="c-result-stack">
            ${state.results
              .map(
                (result) => `
                  <button class="c-result ${result.id === state.selectedResultId ? "is-selected" : ""}" data-action="select-result" data-id="${result.id}">
                    ${resultArtwork(result, "wide")}
                    <span><em>${result.badge}</em><strong>${result.title}</strong><small>${result.version}<br>${result.duration} · ${result.channel}</small></span>
                    <i class="selection-check">${result.id === state.selectedResultId ? icon("check") : ""}</i>
                  </button>
                `,
              )
              .join("")}
          </div>
          <button class="column-action" data-action="add-queue">${icon("plus")}將「${chosen.version}」放到下一步</button>
        </div>

        <div class="pipeline-arrow">→</div>

        <div class="pipeline-column process">
          <div class="column-heading">
            <span><b>2</b><strong>製作 MP3</strong></span>
            <em>${downloadJobs.length}</em>
          </div>
          <p class="column-note">下載、轉檔和加入封面都在這裡完成。</p>
          <div class="c-job-stack">
            ${
              downloadJobs.length
                ? downloadJobs
                    .map(
                      (job) => `
                        <article class="c-job">
                          <div class="job-art">${job.title.slice(0, 1)}</div>
                          <span><strong>${job.title}</strong><small>${job.artist} · ${statusCopy[job.status]}</small></span>
                          <em>${job.progress}%</em>
                          <div class="progress"><i style="width:${job.progress}%"></i></div>
                          <button data-action="advance-job" data-id="${job.id}">${job.status === "downloading" ? "模擬完成" : "開始"}</button>
                        </article>
                      `,
                    )
                    .join("")
                : `<div class="column-empty">從左邊加入一首歌</div>`
            }
          </div>
        </div>

        <div class="pipeline-arrow">→</div>

        <div class="pipeline-column review">
          <div class="column-heading">
            <span><b>3</b><strong>確認歌詞</strong></span>
            <em>${reviewJobs.length}</em>
          </div>
          <p class="column-note">只在時間軸不夠確定時打擾你。</p>
          ${
            reviewJobs.length
              ? reviewJobs
                  .map(
                    (job) => `
                      <article class="lyrics-card">
                        <div class="attention-line">${icon("warning")}要你確認</div>
                        <h3>${job.title}</h3>
                        <p>${job.artist} · 整體偏移 <strong>${job.offset > 0 ? "+" : ""}${job.offset.toFixed(1)} 秒</strong></p>
                        <div class="waveform"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><span style="left:${50 + job.offset * 8}%"></span></div>
                        <div class="nudge">
                          <button data-action="nudge" data-id="${job.id}" data-delta="-0.5">−0.5s</button>
                          <button data-action="preview">${icon("play")}預聽</button>
                          <button data-action="nudge" data-id="${job.id}" data-delta="0.5">+0.5s</button>
                        </div>
                        <button class="approve-button" data-action="approve-lyrics" data-id="${job.id}">${icon("check")}時間正確，加入音樂庫</button>
                      </article>
                    `,
                  )
                  .join("")
              : `<div class="column-empty success">${icon("check")}沒有歌詞等待確認</div>`
          }
        </div>

        <div class="pipeline-arrow">→</div>

        <div class="pipeline-column ready">
          <div class="column-heading">
            <span><b>4</b><strong>準備上車</strong></span>
            <em>${selectedTracks.length}</em>
          </div>
          <p class="column-note">勾選想複製到這隻 USB 的歌曲。</p>
          <div class="c-library">
            ${state.library
              .map(
                (track) => `
                  <button class="${track.selected ? "is-selected" : ""}" data-action="toggle-track" data-id="${track.id}">
                    <span class="check-box ${track.selected ? "is-checked" : ""}">${track.selected ? icon("check") : ""}</span>
                    <span><strong>${track.title}</strong><small>${track.artist}</small></span>
                    <em class="lyric-pill ${track.lyrics}">${track.lyrics === "verified" ? "MP3 + LRC" : "只有 MP3"}</em>
                  </button>
                `,
              )
              .join("")}
          </div>
          <div class="usb-card">
            <div>${icon("usb")}<span><strong>${state.usb.name}</strong><small>${state.usb.format} · ${state.usb.free} 可用</small></span></div>
            <button data-action="export-usb">${state.usb.exportStatus === "done" ? `${icon("check")}複製並核對完成` : `匯出 ${selectedTracks.length} 首歌曲`}</button>
          </div>
        </div>
      </section>
      <div class="prototype-spacer"></div>
    </main>
  `;
}

function renderStateInspector() {
  const chosen = selectedResult();
  const selectedTracks = state.library.filter((track) => track.selected);
  return `
    <button class="inspector-tab" data-action="toggle-inspector" aria-expanded="${state.inspectorOpen}">
      ${icon("tune")}<span>狀態</span>
    </button>
    <div class="inspector-body">
      <div class="inspector-heading">
        <span><em>PROTOTYPE</em><strong>完整狀態</strong></span>
        <button data-action="toggle-inspector" aria-label="關閉狀態">×</button>
      </div>
      <dl>
        <div><dt>目前版本</dt><dd>${currentVariant} · ${variants[currentVariant].name}</dd></div>
        <div><dt>搜尋</dt><dd>${escapeHtml(state.query)}</dd></div>
        <div><dt>已選錄音</dt><dd>${chosen.title}<small>${chosen.version}</small></dd></div>
      </dl>
      <section>
        <h3>下載工作 · ${state.queue.length}</h3>
        ${state.queue
          .map(
            (job) => `
              <article>
                <span><strong>${job.title}</strong><small>${job.artist}</small></span>
                <em class="${job.status}">${statusCopy[job.status]}</em>
                <small>MP3 ${job.progress}% · ${lyricsCopy[job.lyrics]}${job.offset ? ` · ${job.offset > 0 ? "+" : ""}${job.offset.toFixed(1)}s` : ""}</small>
              </article>
            `,
          )
          .join("")}
      </section>
      <section>
        <h3>音樂庫 · ${state.library.length}</h3>
        <p>${selectedTracks.length ? selectedTracks.map((track) => track.title).join("、") : "未選歌曲"} <small>→ USB</small></p>
      </section>
      <section>
        <h3>USB</h3>
        <p>${state.usb.name} · ${state.usb.format}<small>${state.usb.exportStatus === "done" ? "複製完成並已核對" : "等待匯出"}</small></p>
      </section>
      <p class="inspector-note">所有資料只存在記憶體；重新整理即重設。</p>
    </div>
  `;
}

function renderSwitcher() {
  return `
    <button data-switch="-1" aria-label="上一個版本">←</button>
    <span><em>${currentVariant}</em><strong>${variants[currentVariant].name}</strong><small>${variants[currentVariant].note}</small></span>
    <button data-switch="1" aria-label="下一個版本">→</button>
  `;
}

function switchVariant(direction) {
  const keys = Object.keys(variants);
  const nextIndex = (keys.indexOf(currentVariant) + direction + keys.length) % keys.length;
  currentVariant = keys[nextIndex];
  const url = new URL(location.href);
  url.searchParams.set("variant", currentVariant);
  history.replaceState({}, "", url);
  render();
}

function addSelectedToQueue() {
  const result = selectedResult();
  const existing = state.queue.find((job) => job.resultId === result.id);
  if (existing) {
    existing.status = existing.status === "complete" ? "ready" : existing.status;
    return;
  }
  state.queue.unshift({
    id: `q${Date.now()}`,
    resultId: result.id,
    title: result.title,
    artist: result.artist,
    version: result.version,
    status: "ready",
    progress: 0,
    lyrics: "waiting",
    offset: 0,
  });
}

function advanceJob(id) {
  const job = state.queue.find((item) => item.id === id);
  if (!job) return;
  if (job.status === "ready") {
    job.status = "downloading";
    job.progress = 42;
  } else if (job.status === "downloading") {
    job.status = "lyrics-review";
    job.progress = 100;
    job.lyrics = "needs_review";
    job.offset = 0.5;
  }
}

function approveLyrics(id) {
  const job = state.queue.find((item) => item.id === id);
  if (!job) return;
  job.status = "complete";
  job.lyrics = "verified";
  job.offset = 0;
  if (!state.library.some((track) => track.title === job.title && track.artist === job.artist)) {
    state.library.unshift({
      id: `l${Date.now()}`,
      title: job.title,
      artist: job.artist,
      duration: job.title === "海闊天空" ? "5:27" : "3:53",
      lyrics: "verified",
      selected: true,
    });
  }
}

document.addEventListener("click", (event) => {
  const switchButton = event.target.closest("[data-switch]");
  if (switchButton) {
    switchVariant(Number(switchButton.dataset.switch));
    return;
  }

  const trigger = event.target.closest("[data-action]");
  if (!trigger) return;
  const action = trigger.dataset.action;

  if (action === "select-result") state.selectedResultId = trigger.dataset.id;
  if (action === "add-queue") addSelectedToQueue();
  if (action === "advance-job") advanceJob(trigger.dataset.id);
  if (action === "approve-lyrics") approveLyrics(trigger.dataset.id);
  if (action === "toggle-track") {
    const track = state.library.find((item) => item.id === trigger.dataset.id);
    if (track) track.selected = !track.selected;
  }
  if (action === "nudge") {
    const job = state.queue.find((item) => item.id === trigger.dataset.id);
    if (job) job.offset = Math.max(-5, Math.min(5, job.offset + Number(trigger.dataset.delta)));
  }
  if (action === "export-usb") state.usb.exportStatus = "done";
  if (action === "reset") state = createInitialState();
  if (action === "toggle-inspector") state.inspectorOpen = !state.inspectorOpen;

  render();
});

document.addEventListener("submit", (event) => {
  const form = event.target.closest('[data-action="search"]');
  if (!form) return;
  event.preventDefault();
  state.query = form.querySelector(".search-input").value.trim() || "廣東歌";
  state.hasSearched = true;
  render();
});

document.addEventListener("keydown", (event) => {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  if (event.target.matches("input, textarea, [contenteditable]")) return;
  switchVariant(event.key === "ArrowRight" ? 1 : -1);
});

window.addEventListener("popstate", () => {
  currentVariant = getVariant();
  render();
});

render();
