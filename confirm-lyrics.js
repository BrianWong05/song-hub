// PROTOTYPE — Three lyrics-confirmation layouts inside the selected guided flow.

const variants = {
  A: { name: "播放核對", note: "先聽，再做一個簡單決定" },
  B: { name: "逐行時間軸", note: "同時查看每句歌詞和時間證據" },
  C: { name: "沉浸預覽", note: "像車機一樣專心看歌詞播放" },
};

const demoLyrics = [
  { time: 52, text: "城市燈光在窗邊慢慢退後", evidence: "strong" },
  { time: 59, text: "熟悉旋律陪我走過夜色", evidence: "strong" },
  { time: 66, text: "每個路口都有新的選擇", evidence: "strong" },
  { time: 73, text: "回頭一看仍然記得最初", evidence: "medium" },
  { time: 80, text: "明天的路正在遠方等候", evidence: "strong" },
  { time: 87, text: "我把這首歌帶上旅程", evidence: "strong" },
  { time: 94, text: "讓沿途風景替心情伴奏", evidence: "medium" },
  { time: 102, text: "下一段故事慢慢開始", evidence: "strong" },
];

const createInitialState = () => ({
  title: "喜帖街",
  artist: "謝安琪",
  version: "Official Audio",
  duration: 233,
  currentTime: 68,
  isPlaying: false,
  candidateOffset: 0,
  appliedOffset: 0,
  suggestedOffset: 0.5,
  resolution: "needs_review",
  source: "LRCLIB",
  evidence: "本機語音時間核對",
  matchPercent: 92,
  inspectorOpen: false,
});

let state = createInitialState();
let currentVariant = getVariant();
let playbackTimer;

function getVariant() {
  const value = new URLSearchParams(location.search).get("variant")?.toUpperCase();
  return variants[value] ? value : "A";
}

function icon(name) {
  const icons = {
    music:
      '<svg viewBox="0 0 24 24"><path d="M9 18V5l10-2v13"></path><circle cx="6" cy="18" r="3"></circle><circle cx="16" cy="16" r="3"></circle></svg>',
    back: '<svg viewBox="0 0 24 24"><path d="m15 5-7 7 7 7"></path></svg>',
    play: '<svg viewBox="0 0 24 24"><path d="m8 5 11 7-11 7V5Z"></path></svg>',
    pause:
      '<svg viewBox="0 0 24 24"><path d="M8 5v14M16 5v14"></path></svg>',
    check: '<svg viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"></path></svg>',
    warning:
      '<svg viewBox="0 0 24 24"><path d="M12 3 2.8 20h18.4L12 3Z"></path><path d="M12 9v4"></path><path d="M12 17h.01"></path></svg>',
    clock:
      '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"></circle><path d="M12 7v5l3 2"></path></svg>',
    headphones:
      '<svg viewBox="0 0 24 24"><path d="M4 14v-2a8 8 0 0 1 16 0v2"></path><path d="M4 14h4v6H6a2 2 0 0 1-2-2v-4ZM20 14h-4v6h2a2 2 0 0 0 2-2v-4Z"></path></svg>',
    sliders:
      '<svg viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"></path><circle cx="16" cy="7" r="2"></circle><circle cx="8" cy="17" r="2"></circle></svg>',
    file:
      '<svg viewBox="0 0 24 24"><path d="M6 3h8l4 4v14H6V3Z"></path><path d="M14 3v5h5M9 13h6M9 17h6"></path></svg>',
    reset:
      '<svg viewBox="0 0 24 24"><path d="M5 8a8 8 0 1 1-1 7"></path><path d="M5 3v5h5"></path></svg>',
    eye:
      '<svg viewBox="0 0 24 24"><path d="M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6Z"></path><circle cx="12" cy="12" r="2.5"></circle></svg>',
  };
  return `<span class="icon" aria-hidden="true">${icons[name]}</span>`;
}

function formatTime(seconds) {
  const safe = Math.max(0, Math.min(state.duration, seconds));
  const minutes = Math.floor(safe / 60);
  return `${minutes}:${String(Math.floor(safe % 60)).padStart(2, "0")}`;
}

function signedOffset(value) {
  if (value === 0) return "0.0 秒";
  return `${value > 0 ? "+" : "−"}${Math.abs(value).toFixed(1)} 秒`;
}

function currentLineIndex() {
  let current = 0;
  demoLyrics.forEach((line, index) => {
    if (line.time + state.appliedOffset <= state.currentTime) current = index;
  });
  return current;
}

function resolutionCopy() {
  if (state.resolution === "verified") return "歌詞已確認";
  if (state.resolution === "missing") return "保留 MP3，不附歌詞";
  return "等待你確認";
}

function brand() {
  return `
    <a class="brand" href="/prototype/core-flow?variant=A">
      <span class="brand-mark">${icon("music")}</span>
      <span><strong>Song Hub</strong><small>廣東歌收藏工具</small></span>
    </a>
  `;
}

function guidedStepper() {
  return `
    <div class="guided-stepper" aria-label="流程">
      <span class="is-done"><b>${icon("check")}</b>找歌曲</span><i></i>
      <span class="is-active"><b>2</b>確認歌詞</span><i></i>
      <span><b>3</b>放入 USB</span>
    </div>
  `;
}

function waveformBars(count = 54) {
  return Array.from({ length: count }, (_, index) => {
    const height = 18 + ((index * 17 + index * index * 3) % 52);
    const position = index / (count - 1);
    const active = position <= state.currentTime / state.duration ? "is-past" : "";
    return `<i class="${active}" style="height:${height}%"></i>`;
  }).join("");
}

function playerControls(className = "") {
  return `
    <div class="player-controls ${className}">
      <button class="play-button" data-action="toggle-play" aria-label="${state.isPlaying ? "暫停" : "播放"}">
        ${icon(state.isPlaying ? "pause" : "play")}
      </button>
      <span>${formatTime(state.currentTime)}</span>
      <input class="time-slider" type="range" min="0" max="${state.duration}" step="0.5" value="${state.currentTime}" aria-label="播放位置" />
      <span>${formatTime(state.duration)}</span>
    </div>
  `;
}

function offsetControls(compact = false) {
  return `
    <div class="offset-controls ${compact ? "is-compact" : ""}">
      <div class="offset-heading">
        <span>${icon("clock")}<strong>整體時間調整</strong></span>
        <output>${signedOffset(state.appliedOffset)}</output>
      </div>
      <p>如果每句都同樣太早或太遲，只需調整一次。</p>
      <div class="offset-buttons">
        <button data-action="adjust-offset" data-delta="-1">−1s</button>
        <button data-action="adjust-offset" data-delta="-0.5">−0.5s</button>
        <button class="recommended" data-action="use-suggestion">建議 ${signedOffset(state.suggestedOffset)}</button>
        <button data-action="adjust-offset" data-delta="0.5">+0.5s</button>
        <button data-action="adjust-offset" data-delta="1">+1s</button>
      </div>
    </div>
  `;
}

function outcomeBanner() {
  if (state.resolution === "needs_review") return "";
  const verified = state.resolution === "verified";
  return `
    <div class="outcome-banner ${verified ? "verified" : "missing"}">
      ${icon(verified ? "check" : "file")}
      <span>
        <strong>${verified ? "歌詞已確認並會與 MP3 一起保存" : "已保留 MP3，不會附上歌詞檔"}</strong>
        <small>${verified ? `套用整體時間 ${signedOffset(state.appliedOffset)} · Lyrics Resolution: verified` : "之後仍可從音樂庫補回歌詞 · Lyrics Resolution: missing"}</small>
      </span>
      <button data-action="reset">${icon("reset")}重新示範</button>
    </div>
  `;
}

function decisionActions() {
  return `
    <div class="decision-actions">
      <button class="secondary-action" data-action="keep-mp3">${icon("file")}保留 MP3，不要歌詞</button>
      <button class="approve-action" data-action="approve">${icon("check")}歌詞時間正確</button>
    </div>
  `;
}

function render() {
  document.body.dataset.variant = currentVariant;
  const renderer = {
    A: renderVariantA,
    B: renderVariantB,
    C: renderVariantC,
  };
  document.querySelector("#lyrics-app").innerHTML = renderer[currentVariant]();
  document.querySelector("#lyrics-state").innerHTML = renderStateInspector();
  document
    .querySelector("#lyrics-state")
    .classList.toggle("is-closed", !state.inspectorOpen);
  document.querySelector("#lyrics-switcher").innerHTML = renderSwitcher();
}

function renderVariantA() {
  const active = currentLineIndex();
  return `
    <main class="lyrics-page variant-a">
      <header class="guided-header">
        ${brand()}
        ${guidedStepper()}
        <a class="back-link" href="/prototype/core-flow?variant=A">${icon("back")}返回下載列</a>
      </header>

      <section class="guided-title">
        <div>
          <span class="eyebrow">第二步 · 聽一聽就知道</span>
          <h1>確認歌詞有沒有跟上音樂</h1>
          <p>系統發現歌詞可能慢了半秒。播放中間這一段，看看高亮歌詞是否跟聲音同步。</p>
        </div>
        <div class="review-reason">
          ${icon("warning")}
          <span><strong>只差一點點</strong><small>大部分歌詞已對上，建議延後 0.5 秒</small></span>
        </div>
      </section>

      ${outcomeBanner()}

      <section class="guided-review-grid">
        <article class="guided-player-card">
          <div class="album-art">
            <span>喜</span>
            <i></i>
            <em>示範音訊</em>
          </div>
          <div class="track-meta">
            <span class="source-pill">已下載 MP3</span>
            <h2>${state.title}</h2>
            <p>${state.artist} · ${state.version}</p>
            <dl>
              <div><dt>歌詞來源</dt><dd>${state.source}</dd></div>
              <div><dt>核對方式</dt><dd>${state.evidence}</dd></div>
            </dl>
          </div>
          <div class="waveform"><span>${waveformBars()}</span><b style="left:${(state.currentTime / state.duration) * 100}%"></b></div>
          ${playerControls()}
          <p class="demo-note">原型使用虛構示範歌詞，不是原曲內容。</p>
        </article>

        <article class="guided-lyrics-card">
          <div class="lyrics-card-heading">
            <span><strong>同步預覽</strong><small>正在播放 ${formatTime(state.currentTime)}</small></span>
            <em class="${state.resolution}">${resolutionCopy()}</em>
          </div>
          <div class="lyrics-window">
            ${demoLyrics
              .map(
                (line, index) => `
                  <button class="${index === active ? "is-active" : ""} ${index < active ? "is-past" : ""}" data-action="jump-line" data-index="${index}">
                    <time>${formatTime(line.time + state.appliedOffset)}</time>
                    <span>${line.text}</span>
                  </button>
                `,
              )
              .join("")}
          </div>
          ${offsetControls()}
        </article>
      </section>

      <section class="guided-bottom">
        <span><strong>播放幾句後再決定</strong><small>這個選擇只影響歌詞檔，不會刪除 MP3。</small></span>
        ${decisionActions()}
      </section>
      <div class="prototype-spacer"></div>
    </main>
  `;
}

function renderVariantB() {
  const active = currentLineIndex();
  return `
    <main class="lyrics-page variant-b">
      <header class="timeline-header">
        ${brand()}
        <div class="timeline-track">
          <span class="mini-art">喜</span>
          <span><strong>${state.title}</strong><small>${state.artist} · ${state.version}</small></span>
        </div>
        <div class="timeline-status">${icon("warning")}需要確認 · 建議 ${signedOffset(state.suggestedOffset)}</div>
        <a href="/prototype/core-flow?variant=A">${icon("back")}返回</a>
      </header>

      ${outcomeBanner()}

      <section class="timeline-overview">
        <div>
          <span class="eyebrow">逐行時間軸</span>
          <h1>哪一句沒有對上？</h1>
          <p>播放時，高亮線會向下移動。所有句子若一起太早或太遲，再調整整體時間。</p>
        </div>
        <div class="timeline-player">
          <div class="wide-waveform"><span>${waveformBars(86)}</span><b style="left:${(state.currentTime / state.duration) * 100}%"></b></div>
          ${playerControls("timeline-controls")}
        </div>
      </section>

      <section class="timeline-workspace">
        <div class="line-table">
          <div class="line-table-head">
            <span>原本時間</span><span>套用後</span><span>歌詞內容</span><span>核對</span>
          </div>
          ${demoLyrics
            .map(
              (line, index) => `
                <button class="line-row ${index === active ? "is-active" : ""}" data-action="jump-line" data-index="${index}">
                  <time>${formatTime(line.time)}</time>
                  <time class="${state.appliedOffset ? "is-adjusted" : ""}">${formatTime(line.time + state.appliedOffset)}</time>
                  <span>${line.text}</span>
                  <em class="${line.evidence}"><i></i>${line.evidence === "strong" ? "對上" : "較模糊"}</em>
                </button>
              `,
            )
            .join("")}
        </div>

        <aside class="timeline-side">
          <div class="evidence-summary">
            <span>${icon("headphones")}</span>
            <div><strong>${state.matchPercent}% 句子已對上</strong><p>不是歌詞內容有錯，只是整體時間可能慢了半秒。</p></div>
          </div>
          ${offsetControls(true)}
          <dl class="source-details">
            <div><dt>歌詞文字</dt><dd>${state.source}</dd></div>
            <div><dt>時間證據</dt><dd>${state.evidence}</dd></div>
            <div><dt>錄音長度</dt><dd>${formatTime(state.duration)}</dd></div>
            <div><dt>處理結果</dt><dd>${resolutionCopy()}</dd></div>
          </dl>
          ${decisionActions()}
        </aside>
      </section>
      <div class="prototype-spacer"></div>
    </main>
  `;
}

function renderVariantC() {
  const active = currentLineIndex();
  const previous = demoLyrics[Math.max(0, active - 1)];
  const current = demoLyrics[active];
  const next = demoLyrics[Math.min(demoLyrics.length - 1, active + 1)];
  return `
    <main class="lyrics-page variant-c">
      <header class="immersive-header">
        <a href="/prototype/core-flow?variant=A">${icon("back")}返回</a>
        <div><strong>${state.title}</strong><small>${state.artist} · 歌詞同步預覽</small></div>
        <button data-action="reset">${icon("reset")}重設</button>
      </header>

      <section class="immersive-stage">
        <div class="ambient-disc"><i></i><b></b></div>
        <div class="car-preview">
          <div class="car-topline">
            <span>SONG HUB · USB PREVIEW</span>
            <time>${formatTime(state.currentTime)} / ${formatTime(state.duration)}</time>
          </div>
          <div class="immersive-lyrics">
            <p>${previous.text}</p>
            <h1>${current.text}</h1>
            <p>${next.text}</p>
          </div>
          <div class="car-waveform"><span>${waveformBars(72)}</span><b style="left:${(state.currentTime / state.duration) * 100}%"></b></div>
          ${playerControls("immersive-controls")}
        </div>
      </section>

      ${outcomeBanner()}

      <section class="immersive-decision">
        <div class="listening-prompt">
          <span>${icon("headphones")}</span>
          <div><strong>高亮歌詞跟聲音同步嗎？</strong><small>如果每一句都同樣慢一點，就把歌詞延後。</small></div>
        </div>
        <div class="simple-offset">
          <button data-action="adjust-offset" data-delta="-0.5"><span>歌詞太遲</span><small>提前 0.5 秒</small></button>
          <output><span>目前調整</span><strong>${signedOffset(state.appliedOffset)}</strong></output>
          <button data-action="adjust-offset" data-delta="0.5"><span>歌詞太早</span><small>延後 0.5 秒</small></button>
        </div>
        <button class="suggestion-button" data-action="use-suggestion">${icon("clock")}套用系統建議：延後 0.5 秒</button>
        ${decisionActions()}
      </section>
      <div class="prototype-spacer"></div>
    </main>
  `;
}

function renderStateInspector() {
  return `
    <button class="state-tab" data-action="toggle-inspector" aria-expanded="${state.inspectorOpen}">
      ${icon("sliders")}<span>狀態</span>
    </button>
    <div class="state-body">
      <div class="state-heading">
        <span><em>PROTOTYPE</em><strong>歌詞確認狀態</strong></span>
        <button data-action="toggle-inspector" aria-label="關閉">×</button>
      </div>
      <dl>
        <div><dt>頁面版本</dt><dd>${currentVariant} · ${variants[currentVariant].name}</dd></div>
        <div><dt>Library Track</dt><dd>${state.title}<small>${state.artist} · ${state.version}</small></dd></div>
        <div><dt>播放</dt><dd>${formatTime(state.currentTime)} / ${formatTime(state.duration)}<small>${state.isPlaying ? "正在播放" : "已暫停"}</small></dd></div>
        <div><dt>候選歌詞</dt><dd>${state.source}<small>Traditional Chinese · synced</small></dd></div>
        <div><dt>核對證據</dt><dd>${state.evidence}<small>${state.matchPercent}% 句子找到對應</small></dd></div>
        <div><dt>原候選偏移</dt><dd>${signedOffset(state.candidateOffset)}</dd></div>
        <div><dt>建議偏移</dt><dd>${signedOffset(state.suggestedOffset)}</dd></div>
        <div><dt>已套用偏移</dt><dd>${signedOffset(state.appliedOffset)}</dd></div>
        <div><dt>Lyrics Resolution</dt><dd><em class="resolution ${state.resolution}">${state.resolution}</em></dd></div>
      </dl>
      <p>所有操作只改動記憶體中的原型狀態；沒有真正播放、儲存或修改 LRC。</p>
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
  const index = (keys.indexOf(currentVariant) + direction + keys.length) % keys.length;
  currentVariant = keys[index];
  const url = new URL(location.href);
  url.searchParams.set("variant", currentVariant);
  history.replaceState({}, "", url);
  render();
}

function togglePlayback() {
  state.isPlaying = !state.isPlaying;
  clearInterval(playbackTimer);
  if (state.isPlaying) {
    playbackTimer = setInterval(() => {
      state.currentTime += 0.5;
      if (state.currentTime >= state.duration) {
        state.currentTime = 0;
        state.isPlaying = false;
        clearInterval(playbackTimer);
      }
      render();
    }, 500);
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

  if (action === "toggle-play") togglePlayback();
  if (action === "adjust-offset") {
    state.appliedOffset = Math.max(
      -5,
      Math.min(5, state.appliedOffset + Number(trigger.dataset.delta)),
    );
  }
  if (action === "use-suggestion") state.appliedOffset = state.suggestedOffset;
  if (action === "jump-line") {
    const line = demoLyrics[Number(trigger.dataset.index)];
    state.currentTime = line.time + state.appliedOffset;
  }
  if (action === "approve") {
    state.resolution = "verified";
    state.isPlaying = false;
    clearInterval(playbackTimer);
  }
  if (action === "keep-mp3") {
    state.resolution = "missing";
    state.isPlaying = false;
    clearInterval(playbackTimer);
  }
  if (action === "reset") {
    clearInterval(playbackTimer);
    state = createInitialState();
  }
  if (action === "toggle-inspector") state.inspectorOpen = !state.inspectorOpen;

  render();
});

document.addEventListener("input", (event) => {
  if (!event.target.matches(".time-slider")) return;
  state.currentTime = Number(event.target.value);
  render();
});

document.addEventListener("keydown", (event) => {
  if (event.target.matches("input, textarea, [contenteditable]")) return;
  if (event.key === "ArrowLeft") switchVariant(-1);
  if (event.key === "ArrowRight") switchVariant(1);
  if (event.code === "Space") {
    event.preventDefault();
    togglePlayback();
    render();
  }
});

window.addEventListener("popstate", () => {
  currentVariant = getVariant();
  render();
});

render();
