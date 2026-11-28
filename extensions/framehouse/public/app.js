import { icon } from "./icons.js";
import { openEditor } from "./editor.js";

const $ = (s) => document.querySelector(s);
const main = $("#main"),
  dialog = $("#dialog");
const text = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
const attr = text;
const safeUrl = (s) =>
  /^\/(?:art|media|exports)\/[\w.-]+$/.test(s || "") ? s : "";
const tcode = (n) =>
  [Math.floor((n || 0) / 60), Math.floor((n || 0) % 60)]
    .map((v) => String(v).padStart(2, "0"))
    .join(":");
const seconds = (p) => p.shots.reduce((v, s) => v + Number(s.duration), 0);
const btn = (label, ico, action, cls = "soft", data = "") =>
  `<button type="button" class="${cls}" data-action="${action}" ${data}>${ico ? icon(ico, 16) : ""}${label}</button>`;
const ib = (label, ico, action, data = "") =>
  `<button type="button" class="icon-btn" aria-label="${attr(label)}" title="${attr(label)}" data-action="${action}" ${data}>${icon(ico, 17)}</button>`;
const navItems = [
  ["home", "layout-dashboard", "工作台"],
  ["director", "brain-circuit", "导演会话"],
  ["projects", "folder-open", "我的项目"],
  ["assets", "images", "素材库"],
  ["skills", "blocks", "技能库"],
  ["jobs", "list-video", "任务记录"],
  ["providers", "sliders-horizontal", "共享模型与积分"],
];
const pageLabel = (id) => navItems.find((x) => x[0] === id)?.[2] || "创作画布";
const cover = (url, label = "") =>
  safeUrl(url)
    ? `<img class="cover" loading="lazy" src="${attr(url)}" alt="${attr(label)}">`
    : `<div class="cover fallback">${icon("clapperboard", 31)}</div>`;
const skillIcons = {
  directing: "clapperboard",
  motion: "wand-sparkles",
  reference: "scan-line",
  cut: "scissors",
  continuity: "check-check",
  libtv: "notebook-pen",
  "libtv-submit": "radio",
  "libtv-status": "activity",
};
let projects = [],
  assets = [],
  skills = [],
  jobs = [],
  status = {},
  route = "home",
  edit = null,
  directorHandle = null,
  recipes = [],
  sessions = [],
  libraryMode = "工作流",
  collection = "全部",
  composerDraft = "",
  tab = "全部",
  query = "",
  toastTimer,
  dialogCleanup = null,
  jobTimer = null,
  queuedEditor = {},
  navToken = 0,
  filterSort = "updated";
try {
  composerDraft = localStorage.getItem("framehouse.home.brief") || "";
} catch {}
const ui = {
  searchQuery: "",
  projectQuery: "",
  skillQuery: "",
  assetQuery: "",
};
const fieldError = (message) => {
  let n = dialog.querySelector(".error-line");
  if (n) n.textContent = message;
  else toast(message);
};

async function api(path, options = {}) {
  const init = { ...options, headers: { ...options.headers } };
  if (
    init.body &&
    !(init.body instanceof FormData) &&
    typeof init.body !== "string"
  ) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(init.body);
  }
  let res;
  try {
    res = await fetch((location.pathname.startsWith("/framehouse/") && path.startsWith("/api/") ? "/framehouse" : "") + path, init);
  } catch {
    throw Error("无法连接本地工作台，请确认服务正在运行。");
  }
  let result;
  try {
    result = await res.json();
  } catch {
    throw Error("服务返回了无法读取的响应。");
  }
  if (!res.ok) {
    const error = new Error(result.error || "操作失败。");
    error.status = res.status;
    throw error;
  }
  return result;
}
function toast(message) {
  clearTimeout(toastTimer);
  $("#notice").innerHTML = `<div class="toast">${text(message)}</div>`;
  toastTimer = setTimeout(() => $("#notice").replaceChildren(), 3600);
}
function closeDialog() {
  if (dialog.open) dialog.close();
}
dialog.addEventListener("close", () => {
  if (dialog.open) return;
  dialogCleanup?.();
  dialogCleanup = null;
});
function modal(title, body, { wide = false, cleanup = null } = {}) {
  if (dialog.open) dialog.close();
  dialogCleanup?.();
  dialogCleanup = cleanup;
  dialog.classList.toggle("wide", wide);
  dialog.innerHTML = `<div class="modal-head"><h2 id="dialog-title">${text(title)}</h2>${ib("关闭", "x", "close")}</div><div class="modal-body">${body}</div>`;
  dialog.setAttribute("aria-labelledby", "dialog-title");
  dialog.showModal();
}
dialog.addEventListener("click", (e) => {
  if (e.target === dialog) {
    const r = dialog.getBoundingClientRect();
    if (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    )
      closeDialog();
  }
});
function go(id, opts = {}) {
  closeDialog();
  document.body.classList.remove("drawer-open");
  queuedEditor = opts;
  const hash = "#/" + id;
  if (location.hash === hash) {
    renderRoute();
  } else location.hash = hash;
}
function rail() {
  const link = ([id, ico, label]) =>
    `<button class="nav-link ${route === id ? "active" : ""}" data-action="nav" data-id="${id}" title="${label}" ${route === id ? 'aria-current="page"' : ""}>${icon(ico, 18)}<span>${label}</span></button>`;
  $("#rail").innerHTML =
    `<button class="wordmark" data-action="nav" data-id="home" aria-label="Framehouse 首页"><img src="/mark.svg" alt=""><span>Framehouse</span></button><nav aria-label="工作空间" class="nav-group"><span>工作空间</span>${navItems.slice(0, 4).map(link).join("")}</nav><nav aria-label="制作工具" class="nav-group"><span>制作工具</span>${navItems.slice(4).map(link).join("")}</nav><div class="rail-footer">${status.team ? '<a class="nav-link" href="/canvas">返回无限画布</a>' : '<a class="nav-link" href="https://studio.psycioxyxs.my/canvas">打开团队无限画布 ↗</a>'}<button class="nav-link" data-action="settings" title="模型设置">${icon("sliders-horizontal")}<span>模型设置</span></button><div class="local-profile"><div class="avatar">${icon("aperture", 19)}</div><div><strong>${status.team ? "团队工作室" : "个人工作室"}</strong><small>FRAMEHOUSE</small></div></div></div>`;
  $("#topbar").innerHTML =
    `<button class="icon-btn mobile-menu" aria-label="展开导航" data-action="drawer">${icon("menu")}</button><div class="crumb">${icon("panels-top-left", 15)}<span>工作空间</span>${icon("chevron-right", 12)}<b>${pageLabel(route)}</b></div><div class="top-tools"><button class="search-trigger" aria-label="搜索项目、素材和技能" data-action="search">${icon("search", 15)}<span>搜索工作室</span><kbd class="keycap">⌘ K</kbd></button><span class="connection"><i class="dot"></i>${status.team ? "团队在线" : "本地在线"}</span></div>`;
  if (!$(".drawer-scrim")) {
    const b = document.createElement("button");
    b.className = "drawer-scrim";
    b.dataset.action = "drawer";
    b.setAttribute("aria-label", "收起导航");
    document.body.appendChild(b);
  }
}
const pageHeader = (title, subtitle, actions = "") =>
  `<header class="page-title"><div><h1>${text(title)}</h1>${subtitle ? `<p>${text(subtitle)}</p>` : ""}</div><div class="section-actions">${actions}</div></header>`;
const newBtn = () => btn("新建项目", "plus", "new", "primary");
const empty = (title, note = "", action = "") =>
  `<div class="empty">${icon("folder-open", 28)}<strong>${text(title)}</strong>${note ? `<p>${text(note)}</p>` : ""}${action}</div>`;
function card(p) {
  const art = cover(p.cover);
  return `<article class="project-card"><button class="project-open" data-action="open" data-id="${attr(p.id)}"><div class="art-wrap">${art}<span class="duration">${tcode(seconds(p))}</span></div><div class="card-info"><strong>${text(p.title)}</strong><small>${text(p.style || "自由创作")}　·　${p.shots.length} 镜　·　${text(p.ratio)}</small></div></button>${ib("项目操作", "ellipsis", "project-menu", `data-id="${attr(p.id)}"`).replace('class="icon-btn"', 'class="icon-btn card-more"')}</article>`;
}
function hero() {
  return `<section class="hero compose-hero" aria-label="导演创作简报"><div class="hero-bg" style="background-image:url('/art/dune.jpg')"></div><div class="compose-inner"><div class="film-tag">${icon("clapperboard", 15)} 导演工作室 <i></i></div><h2>把简报交给导演</h2><div class="composer"><textarea id="home-brief" aria-label="完整创作简报" maxlength="60000" placeholder="粘贴老板的完整需求，或写下想讨论的创作方向…">${text(composerDraft)}</textarea><div class="compose-actions">${btn("挑选技能", "blocks", "choose-workflow", "compose-skill")}${btn("开始讨论", "arrow-right", "begin-chat", "primary")}</div></div></div><button class="example-link" data-action="demo">看导演会话示例 ${icon("arrow-up-right", 14)}</button></section>`;
}
function home() {
  const quick = [
    ["wand-sparkles", "导演会话", "查看讨论和文字制作包", "sessions"],
    ["workflow", "空白画布", "自由搭建镜头与连线", "blank"],
    ["scan-line", "参考片拆解", "导入视频，识别剪辑节奏", "reference"],
  ];
  return `<section class="page">${pageHeader("创作工作台", "", newBtn())}${hero()}<div class="quick-grid">${quick.map(([i, t, d, a]) => `<button class="quick" data-action="${a}"><i class="quick-icon">${icon(i, 19)}</i><span><strong>${t}</strong><small>${d}</small></span><i class="chev">${icon("arrow-up-right", 15)}</i></button>`).join("")}</div><div class="section-heading"><h2>最近项目</h2>${btn("全部项目", "arrow-right", "nav", "text-btn", 'data-id="projects"')}</div><div class="project-grid">${projects.slice(0, 6).map(card).join("") || empty("还没有项目", "创建一份简报，开始你的第一个分镜。", newBtn())}</div></section>`;
}
function tabs(names) {
  return `<div class="tabs">${names.map((n) => btn(text(n), "", "tab", tab === n ? "selected" : "", `data-id="${attr(n)}" aria-pressed="${tab === n}"`)).join("")}</div>`;
}
function filter(hint, value, kind) {
  return `<label class="field">${icon("search", 14)}<input value="${attr(value)}" aria-label="${hint}" placeholder="${hint}" data-filter="${kind}"></label>`;
}
function projectList() {
  const rows = projects.filter((p) =>
    p.title.toLowerCase().includes(ui.projectQuery.toLowerCase()),
  );
  if (filterSort === "title")
    rows.sort((a, b) => a.title.localeCompare(b.title, "zh"));
  return (
    rows.map(card).join("") ||
    empty("没有找到项目", "可以调整搜索词，或新建项目。")
  );
}
function projectsPage() {
  return `<section class="page">${pageHeader("我的项目", projects.length + " 个项目", btn("导入", "file-input", "import") + newBtn())}<div class="filters">${filter("搜索项目", ui.projectQuery, "project")}<select class="form-select" aria-label="项目排序" data-sort style="width:auto;font-size:12px"><option value="updated">最近修改</option><option value="title" ${filterSort === "title" ? "selected" : ""}>项目名称</option></select></div><div id="filtered" class="project-grid">${projectList()}</div></section>`;
}
function assetList() {
  const kind = { 图片: "image", 视频: "video", 音频: "audio" }[tab];
  return (
    assets
      .filter(
        (a) =>
          (!kind || a.type === kind) &&
          a.name.toLowerCase().includes(ui.assetQuery.toLowerCase()),
      )
      .map(
        (a) =>
          `<article class="asset-card"><button data-action="asset" data-id="${attr(a.id)}"><div class="art-wrap">${a.type === "audio" ? `<div class="cover fallback">${icon("audio-lines", 38)}</div>` : cover(a.thumbnail || a.url)} </div><div class="card-info"><strong>${text(a.name)}</strong><small>${a.type === "audio" ? "音频" : a.type === "video" ? "视频" : "图片"}　·　${a.type === "audio" ? tcode(a.duration) : a.width + " × " + a.height}</small></div></button></article>`,
      )
      .join("") ||
    empty("这里还没有匹配的素材", "导入本地图片、视频或音频即可在镜头中使用。")
  );
}
function assetsPage() {
  return `<section class="page">${pageHeader("素材库", assets.length + " 份素材", btn("导入素材", "upload", "upload", "primary"))}<div class="filters">${tabs(["全部", "图片", "视频", "音频"])}${filter("搜索素材", ui.assetQuery, "asset")}</div><div id="filtered" class="asset-grid">${assetList()}</div></section>`;
}
function toolList() {
  return (
    skills
      .filter(
        (s) =>
          (tab === "全部" || tab === s.category) &&
          (s.name + s.description).includes(ui.skillQuery),
      )
      .map(
        (s) =>
          `<article class="skill-card"><div class="footerline" style="margin-top:0"><i class="skill-icon">${icon(skillIcons[s.id] || "blocks", 22)}</i><span class="caption">${text(s.category)}</span></div><h3>${text(s.name)}</h3><p>${text(s.description)}</p><div class="footerline"><small class="caption">${s.id === "libtv-submit" || s.id === "libtv-status" ? (status.libtv ? "云端已配置" : "需配置 LibTV") : "本地可用"}</small>${btn("使用技能", "arrow-up-right", "skill", "text-btn", `data-id="${attr(s.id)}"`)}</div></article>`,
      )
      .join("") || empty("没有找到技能")
  );
}
const recipeIcons = {
  auto: "wand-sparkles",
  industrial: "clapperboard",
  tvc: "film",
  "shot-design": "camera",
  "film-look": "aperture",
  casting: "scan-line",
  acting: "focus",
  "reverse-cut": "scissors",
  "short-drama": "layers",
  wuxia: "film",
  comedy: "clapperboard",
  animation: "blocks",
  mv: "audio-lines",
  product: "image",
  vertical: "ratio",
  "social-doc": "camera",
  world: "layers",
  post: "scissors",
};
function recipeList() {
  return (
    recipes
      .filter(
        (r) =>
          (tab === "全部" || r.category === tab) &&
          (collection !== "收藏" || r.isFavorite) &&
          (collection !== "我的" || r.isCustom) &&
          (r.name + r.category + r.description)
            .toLowerCase()
            .includes(ui.skillQuery.toLowerCase()),
      )
      .map(
        (r) =>
          `<article class="skill-card recipe-card"><div class="footerline" style="margin-top:0"><i class="skill-icon">${icon(recipeIcons[r.id] || "blocks", 21)}</i><button class="star-recipe ${r.isFavorite ? "on" : ""}" aria-label="${r.isFavorite ? "取消收藏" : "收藏"} ${attr(r.name)}" aria-pressed="${r.isFavorite}" data-action="star-recipe" data-id="${attr(r.id)}">${r.isFavorite ? "★" : "☆"}</button></div><h3>${text(r.name)}</h3><p>${text(r.description)}</p><div class="footerline"><span class="caption">${text(r.category)} · ${r.steps.length} 步</span>${btn("查看工作流", "arrow-up-right", "recipe", "text-btn", `data-id="${r.id}"`)}</div></article>`,
      )
      .join("") ||
    empty(
      collection === "收藏"
        ? "还没有匹配的收藏"
        : collection === "我的"
          ? "还没有个人工作流"
          : "没有找到工作流",
      collection === "我的"
        ? "将你的制作步骤保存后，就能在每次讨论里复用。"
        : "",
    )
  );
}
function skillList() {
  return libraryMode === "工作流" ? recipeList() : toolList();
}
function skillsPage() {
  const cats =
    libraryMode === "工作流"
      ? ["全部", ...new Set(recipes.map((r) => r.category))]
      : ["全部", ...new Set(skills.map((r) => r.category))];
  return `<section class="page">${pageHeader("技能库", "挑选导演的工作方法，或在已有项目中运行制作工具。", btn("新建工作流", "plus", "new-recipe", "primary"))}<div class="library-types">${["工作流", "项目工具"].map((m) => btn(m, "", "library-mode", m === libraryMode ? "selected" : "", `data-id="${m}"`)).join("")}<span class="spacer"></span>${libraryMode === "工作流" ? ["全部", "收藏", "我的"].map((m) => btn(m, "", "collection", m === collection ? "active" : "", `data-id="${m}"`)).join("") : ""}</div><div class="filters">${tabs(cats)}${filter("搜索技能", ui.skillQuery, "skill")}</div><div id="filtered" class="skills-grid">${skillList()}</div></section>`;
}
function recipeDetails(r) {
  modal(
    r.name,
    `<p class="caption">${text(r.description)}</p><ol class="recipe-steps">${r.steps.map((st) => `<li>${text(st)}</li>`).join("")}</ol><div class="modal-actions">${btn(r.isFavorite ? "取消收藏" : "收藏此工作流", "", "star-recipe", "soft", `data-id="${r.id}"`)}${btn("用它和导演讨论", "arrow-right", "use-recipe", "primary", `data-id="${r.id}"`)}</div>`,
  );
}
function newRecipe() {
  simpleForm(
    "保存个人工作流",
    `<label>工作流名称<input name="name" required maxlength="70" autofocus></label><label>分类<select name="category">${["专业影视", "商业广告", "短剧漫剧", "动漫游戏", "音乐 MV", "自媒体创作", "通用技能"].map((v) => `<option>${v}</option>`).join("")}</select></label><label>适用任务<input name="description" maxlength="220"></label><label>自动搭配触发词<input name="triggers" maxlength="490" placeholder="例如：匿名展签、借展校对（选填，用逗号分隔）"></label><label>制作步骤 · 每行一步<textarea name="steps" required placeholder="例如：先核对品牌已确认的事实"></textarea></label>`,
    async (fd) => {
      const result = await api("/api/recipes", {
        method: "POST",
        body: Object.fromEntries(fd),
      });
      recipes.push(result);
      closeDialog();
      collection = "我的";
      libraryMode = "工作流";
      tab = "全部";
      ui.skillQuery = "";
      main.innerHTML = skillsPage();
    },
    "保存工作流",
  );
}
function jobsPage() {
  const labels = {
    queued: "排队中",
    running: "处理中",
    done: "已完成",
    error: "失败",
  };
  return `<section class="page">${pageHeader("任务记录", "本机的成片导出与扩展工具任务", btn("刷新", "refresh-cw", "refresh"))}${jobs.map((j) => `<article class="job">${icon("film", 23)}<div><strong>${text(j.title || "导出任务")}</strong><small>${text(new Date(j.created).toLocaleString("zh-CN"))} · ${text(labels[j.status] || j.status)} ${j.error || j.detail ? " · " + text(j.error || j.detail) : ""}</small></div>${j.status === "running" ? `<progress value="${Number(j.progress)}" max="100"></progress>` : ""}${j.sessionId ? btn("查看会话", "arrow-right", "open-session", "soft", `data-id="${attr(j.sessionId)}"`) : ""}${safeUrl(j.url) ? `<a class="soft" href="${attr(j.url)}" download>${icon("download", 15)} 下载结果</a>` : ""}</article>`).join("") || empty("还没有任务记录", "在画布中导出成片后，可以在这里查看进度和下载文件。")}</section>`;
}
async function load() {
  [projects, assets, skills, status, recipes, sessions] = await Promise.all(
    [
      "/api/projects?summary=1",
      "/api/assets",
      "/api/skills",
      "/api/status",
      "/api/recipes",
      "/api/director",
    ].map((p) => api(p)),
  );
}
let committedHash = location.hash;
async function renderRoute() {
  const token = ++navToken;
  clearTimeout(jobTimer);
  const target = decodeURIComponent(
    location.hash.replace(/^#\/?/, "") || "home",
  );
  if (directorHandle) {
    directorHandle.dispose?.();
    directorHandle = null;
  }
  const old = edit;
  edit = null;
  try {
    if (old) {
      try {
        await old.flush();
      } catch (e) {
        edit = old;
        history.replaceState(null, "", committedHash || "#/home");
        throw e;
      }
      old.dispose();
    }
    const next = target.startsWith("project/")
      ? "editor"
      : target.startsWith("director/")
        ? "director"
        : navItems.some((x) => x[0] === target)
          ? target
          : "home";
    if (next !== route) tab = "全部";
    route = next;
    await load();
    if (token !== navToken) return;
    document.body.classList.toggle("editor-open", route === "editor");
    committedHash = location.hash;
    if (route === "editor") {
      const id = target.slice(8);
      const project = projects.some((p) => p.id === id)
        ? await api("/api/projects/" + encodeURIComponent(id))
        : null;
      if (!project) {
        go("projects");
        toast("项目已不存在。");
        return;
      }
      const opts = queuedEditor;
      queuedEditor = {};
      main.innerHTML = "";
      edit = await openEditor(project, main, api, {
        home: () => go("projects"),
        directorSession: project.directorSession || "",
        goDirector: () =>
          go("director/" + encodeURIComponent(project.directorSession)),
        assets: () => go("assets"),
        skills: () => go("skills"),
        refresh: () => renderRoute(),
        settings,
        toast,
        ...opts,
      });
      document.title = project.title + " · Framehouse";
      return;
    }
    rail();
    if (route === "providers") {
      const { openProviders } = await import("./providers.js");
      if (token !== navToken) return;
      document.title = "共享模型与积分 · Framehouse";
      const host = document.createElement("div"); main.replaceChildren(host);
      await openProviders(host, api, (id) => go("director", {engine: "relay:" + id}));
      return;
    }
    if (route === "director") {
      const { openDirector } = await import("./director.js");
      const opts = queuedEditor;
      queuedEditor = {};
      main.replaceChildren();
      if (token !== navToken) return;
      const handle = await openDirector(
        main,
        api,
        {
          go,
          toast,
          settings,
          defaultRecipe: opts.recipe,
          defaultEngine: opts.engine,
          brief: opts.brief || "",
        },
        target.split("/")[1] || "",
      );
      if (token === navToken) directorHandle = handle;
      else handle?.dispose?.();
      document.title = "导演会话 · Framehouse";
      return;
    }
    if (route === "jobs") jobs = await api("/api/jobs");
    if (token !== navToken) return;
    main.innerHTML = {
      home,
      projects: projectsPage,
      assets: assetsPage,
      skills: skillsPage,
      jobs: jobsPage,
    }[route]();
    document.title = pageLabel(route) + " · Framehouse";
    if (
      route === "jobs" &&
      jobs.some((j) => ["running", "queued"].includes(j.status))
    )
      jobTimer = setTimeout(() => renderRoute(), 1800);
    window.scrollTo(0, 0);
  } catch (e) {
    if (edit) {
      toast(e.message);
      return;
    }
    main.innerHTML = `<section class="page">${empty("工作台未能打开", e.message, btn("重试", "refresh-cw", "refresh"))}</section>`;
  }
}
function simpleForm(id, content, action, button = "确认") {
  modal(
    id,
    `<form class="form" id="action-form">${content}<p class="error-line" role="alert"></p><div class="modal-actions">${btn("取消", "", "close")}<button class="primary" type="submit">${text(button)}</button></div></form>`,
  );
  const form = $("#action-form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const submit = form.querySelector("[type=submit]");
    if (submit.disabled) return;
    submit.disabled = true;
    const previous = submit.textContent;
    submit.textContent = "处理中…";
    try {
      await action(new FormData(form), form);
    } catch (err) {
      fieldError(err.message);
    } finally {
      submit.disabled = false;
      submit.textContent = previous;
    }
  };
}
function newProject(mode = "new", asset = null) {
  const isBlank = mode === "blank";
  simpleForm(
    isBlank ? "新建空白画布" : asset ? "从素材创建项目" : "新建创作项目",
    `<label>项目名称<input name="title" maxlength="100" required placeholder="为这部作品命名" value="${attr(asset ? asset.name.replace(/\.[^.]+$/, "") : "")}" autofocus></label>${isBlank ? "" : `<label>创作简报<textarea name="brief" placeholder="故事发生在哪里？你想让观众看到什么？" ${mode === "brief" ? "required" : ""}></textarea></label>`}<div class="form-pair"><label>画幅<select name="ratio"><option>16:9</option><option>9:16</option><option>1:1</option><option>2.39:1</option></select></label><label>创作类型<select name="style"><option>叙事短片</option><option>产品广告</option><option>自然纪录</option><option>音乐影像</option><option>科幻叙事</option></select></label></div>`,
    async (fd) => {
      const entry = Object.fromEntries(fd);
      if (asset) {
        if (asset.type === "audio") entry.audioAssetId = asset.id;
        else {
          entry.shots = [
            {
              title: asset.name,
              assetId: asset.id,
              duration:
                asset.type === "video"
                  ? Math.max(0.1, Math.min(15, asset.duration))
                  : 4,
            },
          ];
        }
      }
      const p = await api("/api/projects", { method: "POST", body: entry });
      go("project/" + p.id, {
        openDirector: mode === "brief" || !!entry.brief,
      });
    },
    mode === "brief" ? "进入导演编排" : "创建并打开",
  );
}
function projectMenu(p) {
  modal(
    p.title,
    `<div class="menu-list">${btn("打开创作画布", "workflow", "open", "soft", `data-id="${p.id}"`)}${btn("重命名", "notebook-pen", "rename", "soft", `data-id="${p.id}"`)}${btn("复制项目", "copy", "duplicate", "soft", `data-id="${p.id}"`)}<a class="soft" href="${location.pathname.startsWith('/framehouse/') ? '/framehouse' : ''}/api/projects/${p.id}/export?format=bundle" download>${icon("download", 16)} 下载含素材项目包</a>${btn("删除项目", "trash-2", "delete", "soft danger", `data-id="${p.id}"`)}</div>`,
  );
}
function fileModal(kind) {
  const project = kind === "import",
    ref = kind === "reference";
  const accept = project
    ? ".zip,.json"
    : ref
      ? "video/*"
      : "image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm,audio/*";
  simpleForm(
    project ? "导入项目" : ref ? "拆解参考视频" : "导入素材",
    `<label class="upload-zone">${icon("upload", 26)}<span>${project ? "选择项目包或项目 JSON" : ref ? "选择参考视频" : "选择本地图片、视频或音频"}</span><input type="file" name="file" accept="${accept}" ${!project && !ref ? "multiple" : ""} required></label><p class="caption">${project ? "项目包包含被引用的原始素材。JSON 使用此工作室中已有的素材。" : ref ? "将检测前 10 分钟的画面切换，生成可用于粗剪的时间点。" : "支持多选。每个请求最多 384 MB。"}</p>`,
    async (fd) => {
      const files = fd.getAll("file");
      let result;
      for (const f of files) {
        const send = new FormData();
        send.append("file", f);
        result = await api(project ? "/api/import" : "/api/assets", {
          method: "POST",
          body: send,
        });
      }
      if (project) {
        go("project/" + result.id);
        return;
      }
      if (ref) {
        result = await api("/api/assets/" + result.id + "/analyze", {
          method: "POST",
        });
        await load();
        assetDetail(result);
        return;
      }
      closeDialog();
      toast("已导入 " + files.length + " 份素材");
      go("assets");
    },
    project ? "导入并打开" : ref ? "导入并检测切点" : "导入素材",
  );
}
function assetDetail(a) {
  const src = safeUrl(a.url),
    tools = status.tools || {};
  const media =
    a.type === "image"
      ? `<img class="modal-detail" alt="${attr(a.name)}" src="${src}">`
      : `<${a.type === "video" ? "video" : "audio"} class="modal-detail" controls preload="metadata" src="${src}"></${a.type === "video" ? "video" : "audio"}>`;
  modal(
    a.name,
    `${media}<p class="caption">${text(a.source || "素材库")}　·　${a.width ? a.width + " × " + a.height + "　·　" : ""}${a.duration ? tcode(a.duration) : "静态图像"}</p>${a.type === "video" ? `<p class="caption" style="margin-top:8px">${Array.isArray(a.cuts) ? "已检测 " + a.analyzedSeconds + " 秒，找到 " + a.cuts.length + " 个切点。" : "尚未检测镜头切点。"}</p><p class="cut-list">${(a.cuts || []).map((n) => n.toFixed(2) + "s").join("　")}</p>` : ""}<div class="row row-wrap" style="margin-top:15px">${btn("用素材建项目", "folder-plus", "asset-project", "primary", `data-id="${a.id}"`)}${a.type === "video" ? btn("检测切点", "scan-line", "asset-analyze", "soft", `data-id="${a.id}"`) : ""}${a.type === "video" && tools["rea-video"] ? btn("深度拆片", "film", "upstream", "soft", `data-id="${a.id}" data-tool="rea-video"`) : ""}${a.type === "video" && tools.autoclip ? btn("AutoClip 剪辑", "scissors", "upstream", "soft", `data-id="${a.id}" data-tool="autoclip"`) : ""}</div><p class="error-line"></p>`,
    { wide: true },
  );
}
function chooseSkill(id) {
  const sk = skills.find((s) => s.id === id);
  if (!projects.length) {
    newProject();
    return;
  }
  simpleForm(
    sk.name,
    `<p class="caption">${text(sk.description)}</p><label>制作项目<select name="project">${projects.map((p) => `<option value="${p.id}">${text(p.title)}</option>`).join("")}</select></label><p class="caption"><a href="${attr(sk.source)}" target="_blank" rel="noreferrer">查看参考技能仓库 ↗</a></p>`,
    async (fd) => go("project/" + fd.get("project"), { initialSkill: id }),
    "进入项目",
  );
}
function preview(p) {
  if (!p.shots.length) {
    toast("请先添加镜头。");
    return;
  }
  let t = 0,
    playing = true,
    timer,
    last = performance.now(),
    idx = -1,
    audio = null;
  const score = assets.find((a) => a.id === p.audioAssetId);
  if (score) {
    audio = new Audio(safeUrl(score.url));
    audio.loop = true;
    audio.volume = 0.28;
    audio.play().catch(() => {});
  }
  modal(
    p.title + " · 样片预览",
    `<div class="preview-box" id="screen"></div><div class="row">${ib("暂停／播放", "pause", "preview-toggle")}<input type="range" min="0" step=".05" max="${seconds(p)}" value="0" aria-label="播放位置" style="flex:1;accent-color:var(--acid)" id="play-range"><span class="caption" id="play-time"></span></div>`,
    {
      wide: true,
      cleanup: () => {
        clearInterval(timer);
        audio?.pause();
      },
    },
  );
  function paint(force = false) {
    let at = 0,
      i = p.shots.findIndex((s) => {
        if (t < at + s.duration) return true;
        at += s.duration;
        return false;
      });
    if (i < 0) {
      i = p.shots.length - 1;
      at = seconds(p) - p.shots[i].duration;
    }
    const s = p.shots[i],
      a = assets.find((a) => a.id === s.assetId);
    if (idx !== i || force) {
      idx = i;
      const src = safeUrl(a?.url);
      $("#screen").innerHTML =
        (a?.type === "video"
          ? `<video playsinline src="${src}"></video>`
          : src
            ? `<img src="${src}" alt="${attr(s.title)}">`
            : `<span>${text(s.title)} · 尚无画面</span>`) +
        (s.voiceover
          ? `<span class="preview-cap">${text(s.voiceover)}</span>`
          : "");
      const v = $("#screen video");
      if (v) {
        v.currentTime = (s.trimStart || 0) + t - at;
        if (playing) v.play().catch(() => {});
      }
    }
    $("#play-range").value = t;
    $("#play-time").textContent = tcode(t) + " / " + tcode(seconds(p));
  }
  const toggle = dialog.querySelector("[data-action=preview-toggle]");
  function sync() {
    toggle.innerHTML = icon(playing ? "pause" : "play", 17);
    const v = $("#screen video");
    if (playing) {
      v?.play().catch(() => {});
      audio?.play().catch(() => {});
    } else {
      v?.pause();
      audio?.pause();
    }
  }
  toggle.onclick = () => {
    if (t >= seconds(p)) {
      t = 0;
      idx = -1;
      if (audio) audio.currentTime = 0;
    }
    playing = !playing;
    last = performance.now();
    paint();
    sync();
  };
  $("#play-range").oninput = (e) => {
    t = Number(e.target.value);
    last = performance.now();
    if (audio) audio.currentTime = t % Math.max(0.1, score.duration);
    paint(true);
  };
  paint();
  timer = setInterval(() => {
    if (!dialog.open || !$("#screen")) return;
    if (playing) {
      const n = performance.now();
      t = Math.min(seconds(p), t + (n - last) / 1000);
      last = n;
      if (t >= seconds(p)) {
        playing = false;
        sync();
      }
      paint();
    }
  }, 100);
}
async function settings() {
  if (status.team) { go("providers"); return; }
  const s = await api("/api/status"),
    cfg = s.config,
    lm = s.localModel || {};
  const localBox = `<fieldset><legend>本机导演模型</legend><p class="settings-note">${text(lm.label || "Qwen2.5 1.5B Instruct")} · ${lm.installed ? (lm.active ? "运行中" : "权重已就绪") : "需用「本机模型.command」安装"}。模型在这台 Mac 上推理。</p><div class="row">${btn(lm.selected && lm.active ? "停用本机模型" : "启用本机模型", "cpu", "local-model", "soft", 'data-mode="' + (lm.selected && lm.active ? "stop" : "start") + '" ' + (!lm.installed ? "disabled" : ""))}</div></fieldset>`;
  const field = (name, label, type = "text", hint = "") =>
    `<label>${label}<input type="${type}" autocomplete="off" name="${name}" value="${type === "password" ? "" : attr(cfg[name])}" placeholder="${attr(type === "password" ? (cfg[name] ? "已保存；留空保留" : "尚未设置") : hint)}"></label>`;
  simpleForm(
    "模型与连接",
    `${localBox}<p class="settings-note">密钥只保存在本机。远端模型和 LibTV 使用各自账户的额度。</p><fieldset><legend>分镜模型 · OpenAI 兼容接口</legend>${field("modelBase", "Base URL", "url", "https://…/v1")}<div class="form-pair">${field("modelName", "模型名", "text", "供应商的 model ID")}${field("modelKey", "API Key", "password")}</div></fieldset><fieldset><legend>图像模型 · Images API</legend>${field("imageBase", "Base URL", "url", "https://…/v1")}<div class="form-pair">${field("imageName", "模型名", "text", "支持 b64_json 的模型")}${field("imageKey", "API Key", "password")}</div></fieldset><fieldset><legend>LibTV Agent</legend>${field("libtvKey", "Access Key", "password")}</fieldset><p class="settings-note">FFmpeg ${s.ffmpeg ? "已就绪" : "未安装"}　·　REA Video ${s.tools?.["rea-video"] ? "已连接" : "未安装"}　·　AutoClip ${s.tools?.autoclip ? "已连接" : "未安装"}</p><label><span><input type="checkbox" name="forget"> 清除已保存的全部密钥</span></label>`,
    async (fd) => {
      const cfg = {};
      for (const [k, v] of fd) {
        if (k === "forget" || (k.endsWith("Key") && !v)) continue;
        cfg[k] = v;
      }
      if (fd.has("forget"))
        ["imageKey", "modelKey", "libtvKey"].forEach((k) => (cfg[k] = ""));
      status = await api("/api/settings", { method: "POST", body: cfg });
      closeDialog();
      toast("模型设置已保存。");
      if (route === "editor") {
        await renderRoute();
      } else if (route === "skills") {
        await renderRoute();
      }
    },
    "保存设置",
  );
}
function search() {
  const entries = [
    ...projects.map((x) => ["open", x.id, x.title, "项目", "folder"]),
    ...assets.map((x) => ["asset", x.id, x.name, "素材", "images"]),
    ...recipes.map((x) => ["recipe", x.id, x.name, "工作流", "workflow"]),
    ...sessions.map((x) => [
      "open-session",
      x.id,
      x.title,
      "会话",
      "brain-circuit",
    ]),
    ...skills.map((x) => ["skill", x.id, x.name, "项目工具", "blocks"]),
  ];
  modal(
    "搜索工作室",
    `<label class="field">${icon("search", 17)}<input autofocus id="global-query" style="width:100%" placeholder="搜索会话、项目、素材或技能"></label><div class="search-list" id="matches"></div>`,
  );
  function results(q) {
    $("#matches").innerHTML =
      entries
        .filter((e) => e[2].toLowerCase().includes(q.trim().toLowerCase()))
        .slice(0, 30)
        .map(
          ([a, id, n, k, i]) =>
            `<button class="search-result" data-action="${a}" data-id="${attr(id)}">${icon(i, 15)}${text(n)}<small>${k}</small></button>`,
        )
        .join("") || empty("没有搜索结果");
  }
  results("");
  $("#global-query").oninput = (e) => results(e.target.value);
  $("#global-query").onkeydown = (e) => {
    if (e.key === "Enter") $("#matches button")?.click();
    if (e.key === "ArrowDown") {
      e.preventDefault();
      $("#matches button")?.focus();
    }
  };
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-action]");
  if (!b || b.disabled || b.closest(".fh-ed")) return;
  const a = b.dataset.action,
    id = b.dataset.id,
    asset = assets.find((x) => x.id === id);
  try {
    const p = ["duplicate", "preview", "rename"].includes(a)
      ? await api("/api/projects/" + encodeURIComponent(id))
      : projects.find((x) => x.id === id);
    switch (a) {
      case "begin-chat": {
        const value = document.querySelector("#home-brief")?.value.trim() || "";
        if (!value) {
          go("director");
          break;
        }
        b.disabled = true;
        b.textContent = "正在打开…";
        const session = await api("/api/director", {
          method: "POST",
          body: { brief: value, recipe: "auto", engine: "ondevice" },
        });
        composerDraft = "";
        try {
          localStorage.removeItem("framehouse.home.brief");
        } catch {}
        go("director/" + session.id);
        break;
      }
      case "open-session":
        go("director/" + encodeURIComponent(id));
        break;
      case "demo":
        go("director/studio-tour");
        break;
      case "sessions":
        go("director");
        break;
      case "choose-workflow":
        libraryMode = "工作流";
        go("skills");
        break;
      case "library-mode":
        libraryMode = id;
        tab = "全部";
        ui.skillQuery = "";
        main.innerHTML = skillsPage();
        break;
      case "collection":
        collection = id;
        main.innerHTML = skillsPage();
        break;
      case "recipe":
        recipeDetails(recipes.find((r) => r.id === id));
        break;
      case "new-recipe":
        newRecipe();
        break;
      case "use-recipe":
        go("director", { recipe: id, brief: composerDraft });
        break;
      case "star-recipe": {
        const old = recipes.find((r) => r.id === id);
        const updated = await api(
          "/api/recipes/" + encodeURIComponent(id) + "/favorite",
          { method: "POST", body: { value: !old.isFavorite } },
        );
        Object.assign(old, updated);
        if (dialog.open) recipeDetails(old);
        if (route === "skills") main.innerHTML = skillsPage();
        break;
      }
      case "nav":
        go(id);
        break;
      case "open":
        go("project/" + id);
        break;
      case "close":
        closeDialog();
        break;
      case "drawer":
        document.body.classList.toggle("drawer-open");
        break;
      case "local-model": {
        b.disabled = true;
        b.textContent =
          b.dataset.mode === "start" ? "正在加载权重…" : "正在停用…";
        await api("/api/local-model", {
          method: "POST",
          body: { action: b.dataset.mode },
        });
        closeDialog();
        toast(
          b.dataset.mode === "start"
            ? "本机导演模型已启用。"
            : "已切回自定义模型配置。",
        );
        await renderRoute();
        break;
      }
      case "new":
      case "brief":
      case "blank":
        newProject(a);
        break;
      case "refresh":
        await renderRoute();
        break;
      case "search":
        search();
        break;
      case "settings":
        await settings();
        break;
      case "project-menu":
        projectMenu(p);
        break;
      case "preview":
        preview(p);
        break;
      case "reference":
      case "upload":
      case "import":
        fileModal(a);
        break;
      case "tab":
        tab = id;
        main.innerHTML = route === "skills" ? skillsPage() : assetsPage();
        break;
      case "asset":
        assetDetail(asset);
        break;
      case "asset-project":
        newProject("asset", asset);
        break;
      case "asset-analyze":
        b.disabled = true;
        b.textContent = "检测中…";
        {
          const result = await api("/api/assets/" + id + "/analyze", {
            method: "POST",
          });
          await load();
          assetDetail(result);
        }
        break;
      case "upstream": {
        const tool = b.dataset.tool;
        const send = async (fd) => {
          const opts = {};
          if (fd) {
            opts.platform = fd.get("platform");
            const file = fd.get("srt");
            if (file?.size) {
              if (file.size > 512000) throw Error("SRT 文件最多 512 KB。");
              opts.srt = await file.text();
            }
          }
          await api("/api/assets/" + id + "/" + tool, {
            method: "POST",
            body: opts,
          });
          go("jobs");
        };
        if (tool === "autoclip") {
          simpleForm(
            "运行 AutoClip",
            `<p class="caption">从参考片的字幕寻找高光，导出适合发布平台的片段。未提供字幕时，使用 AutoClip 自己配置的转写服务。</p><label>发布平台<select name="platform"><option value="douyin">抖音</option><option value="xiaohongshu">小红书</option><option value="bilibili">哔哩哔哩</option><option value="tiktok">TikTok</option><option value="instagram_reels">Instagram Reels</option><option value="youtube_shorts">YouTube Shorts</option></select></label><label>外挂 SRT 字幕（可选）<input name="srt" type="file" accept=".srt"></label>`,
            send,
            "提交剪辑",
          );
        } else await send();
        break;
      }
      case "skill":
        chooseSkill(id);
        break;
      case "rename":
        simpleForm(
          "重命名项目",
          `<label>项目名称<input name="title" value="${attr(p.title)}" required maxlength="100" autofocus></label>`,
          async (fd) => {
            const renamed = await api("/api/projects/" + id, {
              method: "PUT",
              body: { ...p, title: fd.get("title") },
            });
            projects = [renamed, ...projects.filter((item) => item.id !== id)];
            if (
              ui.projectQuery &&
              !renamed.title
                .toLowerCase()
                .includes(ui.projectQuery.toLowerCase())
            )
              ui.projectQuery = renamed.title;
            main.innerHTML = route === "projects" ? projectsPage() : home();
            closeDialog();
            toast("项目已重命名。");
          },
          "保存",
        );
        break;
      case "duplicate": {
        const n = await api("/api/projects", {
          method: "POST",
          body: { ...p, title: p.title + " · 副本" },
        });
        go("project/" + n.id);
        break;
      }
      case "delete":
        simpleForm(
          "删除项目",
          `<p>确定删除「${text(p.title)}」和它的工作记录？素材库中的原始文件会保留。</p>`,
          async () => {
            await api("/api/projects/" + id, {
              method: "DELETE",
              body: { revision: p.revision },
            });
            closeDialog();
            await renderRoute();
            toast("项目已删除。");
          },
          "删除项目",
        );
        break;
    }
  } catch (err) {
    if (dialog.open) fieldError(err.message);
    else toast(err.message);
    if (a === "begin-chat") {
      b.disabled = false;
      b.textContent = "开始讨论";
    }
    if (a === "local-model") {
      b.disabled = false;
      b.textContent = "重试";
    }
    if (a === "asset-analyze") {
      b.disabled = false;
      b.textContent = "重新检测";
    }
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "home-brief") {
    composerDraft = e.target.value;
    try {
      localStorage.setItem("framehouse.home.brief", composerDraft);
    } catch {}
    return;
  }
  const kind = e.target.dataset.filter;
  if (!kind) return;
  ui[kind + "Query"] = e.target.value;
  $("#filtered").innerHTML = {
    project: projectList,
    asset: assetList,
    skill: skillList,
  }[kind]();
});
document.addEventListener("change", (e) => {
  if (e.target.hasAttribute("data-sort")) {
    filterSort = e.target.value;
    $("#filtered").innerHTML = projectList();
  }
});
document.addEventListener("keydown", (e) => {
  if (
    (e.ctrlKey || e.metaKey) &&
    e.key.toLowerCase() === "k" &&
    route !== "editor"
  ) {
    e.preventDefault();
    search();
  }
  if (e.key === "Escape") document.body.classList.remove("drawer-open");
});
window.addEventListener("hashchange", renderRoute);
renderRoute();
